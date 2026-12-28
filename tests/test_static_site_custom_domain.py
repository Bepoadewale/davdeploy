"""A static website's own hostname: the certificate request, then attaching it once DNS validates."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest
from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
from davdeploy.generated_plan_pricing import ZERO_DIRECT_CHARGE_RESOURCE_TYPES
from davdeploy.generated_plan_static_site_policy import check_static_site_blueprint
from davdeploy.nova_apply_access import (
    ACM_CEILING_PATTERNS,
    ACM_CERTIFICATE_ACTIONS,
    BlueprintApplyScope,
    NovaApplyAccessPolicyError,
    build_nova_apply_access_policy,
    proposal_blueprint_flags,
    static_site_simulation_targets,
)
from davdeploy.nova_custom_domain import (
    CustomDomainBinding,
    CustomDomainError,
    DnsRecord,
    custom_domain_of,
    custom_domain_state,
    normalize_custom_domain,
    record_published,
)
from davdeploy.nova_static_site_blueprint import static_site_publish_block, static_site_resources

from tests.test_static_website_blueprint import site

FIXTURES = Path(__file__).parent / "fixtures" / "static-website-domain"
ACCOUNT = "654654474502"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-3964addb-9f00-4c87-b829-2c3cd3b0b48c"
HOST = "calc.davdeploy.tech"
# Every ACM action, from the Service Authorization Reference.
ACM_ACTIONS = {
    "acm:AddTagsToCertificate", "acm:DeleteCertificate", "acm:DescribeCertificate", "acm:ExportCertificate",
    "acm:GetAccountConfiguration", "acm:GetCertificate", "acm:ImportCertificate", "acm:ListCertificates",
    "acm:ListTagsForCertificate", "acm:PutAccountConfiguration", "acm:RemoveTagsFromCertificate",
    "acm:RenewCertificate", "acm:RequestCertificate", "acm:ResendValidationEmail", "acm:RevokeCertificate",
    "acm:SearchCertificates", "acm:UpdateCertificateOptions",
}


def plan(phase: str) -> dict:
    return json.loads((FIXTURES / f"{phase}-plan.json").read_text())


def proposal(phase: str) -> GeneratedDeploymentProposal:
    return GeneratedDeploymentProposal.model_validate_json((FIXTURES / f"{phase}-proposal.json").read_text())


def resources(document: dict) -> tuple[dict, ...]:
    return tuple(document["planned_values"]["root_module"]["resources"])


def findings(phase: str, document: dict | None = None, value: GeneratedDeploymentProposal | None = None):
    document, value = document or plan(phase), value or proposal(phase)
    configuration = {"resource": {"terraform_data": {"static_site_publish": static_site_publish_block(value)}}}
    return {code for severity, code, *_ in check_static_site_blueprint(
        document, resources(document), account_id=ACCOUNT, proposal=value, trusted_configuration=configuration,
    ) if severity == "deny"}


def change(document: dict, address: str) -> dict:
    return next(item for item in document["resource_changes"] if item["address"] == address)


@pytest.mark.parametrize("value", ["https://shop.example.com", "*.example.com", "localhost", "x.cloudfront.net",
                                   "a..b.com", "-a.example.com", 5])
def test_only_a_bare_public_hostname_is_a_custom_domain(value):
    with pytest.raises(CustomDomainError):
        normalize_custom_domain(value)


def test_a_hostname_is_kept_in_canonical_form():
    assert normalize_custom_domain(" Shop.Example.COM. ") == "shop.example.com"
    assert custom_domain_of({"target": {"custom_domain": "WWW.example.com"}}) == "www.example.com"
    assert custom_domain_of({"target": {}}) is None


def test_the_first_deploy_requests_the_certificate_and_keeps_cloudfronts_domain():
    compiled = static_site_resources(account_id=ACCOUNT, suffix="a" * 20, site=site(),
                                     custom_domain=CustomDomainBinding(HOST))
    kinds = [item["resource_type"] for item in compiled]
    distribution = next(item for item in compiled if item["resource_type"] == "aws_cloudfront_distribution")

    assert "aws_acm_certificate" in kinds and "aws_acm_certificate_validation" not in kinds
    assert "aliases" not in distribution["arguments"]
    assert distribution["arguments"]["viewer_certificate"] == [{"cloudfront_default_certificate": True}]


def test_attaching_waits_for_the_certificate_then_serves_the_hostname():
    compiled = static_site_resources(account_id=ACCOUNT, suffix="a" * 20, site=site(),
                                     custom_domain=CustomDomainBinding(HOST, attach=True))
    distribution = next(item for item in compiled if item["resource_type"] == "aws_cloudfront_distribution")

    assert distribution["arguments"]["aliases"] == [HOST]
    assert distribution["arguments"]["viewer_certificate"][0]["minimum_protocol_version"] == "TLSv1.2_2021"
    assert "site-certificate-ready" in distribution["depends_on"]


@pytest.mark.parametrize("phase", ["request", "attach"])
def test_both_phases_pass_policy_with_only_reviews(phase):
    assert findings(phase) == set()


def test_policy_denies_a_hostname_the_proposal_does_not_approve():
    document = plan("attach")
    for address in ("aws_acm_certificate.site_certificate", "aws_cloudfront_distribution.site"):
        item = next(entry for entry in resources(document) if entry["address"] == address)
        key = "domain_name" if "certificate" in address else "aliases"
        item["values"][key] = "evil.example.com" if key == "domain_name" else ["evil.example.com"]

    assert "static_site_custom_domain_invalid" in findings("attach", document)


def test_policy_denies_an_alias_without_the_validated_certificate():
    document = plan("attach")
    distribution = document["configuration"]["root_module"]["resources"]
    configured = next(item for item in distribution if item["address"] == "aws_cloudfront_distribution.site")
    configured["depends_on"] = [item for item in configured.get("depends_on", []) if "ready" not in item]

    assert "static_site_edge_settings_invalid" in findings("attach", document)


def test_policy_denies_an_attached_plan_for_a_request_only_approval():
    assert "static_site_custom_domain_invalid" in findings("attach", plan("attach"), proposal("request"))


def test_a_public_certificate_and_its_wait_are_free():
    assert "aws_acm_certificate_validation" in ZERO_DIRECT_CHARGE_RESOURCE_TYPES


def _scope(document: dict) -> BlueprintApplyScope:
    bucket = change(document, "aws_s3_bucket.site_bucket")["change"]["after"]
    flags = proposal_blueprint_flags({item["type"] for item in document["resource_changes"]})
    assert flags["domain_certificate"]
    return BlueprintApplyScope(name_suffix=bucket["bucket"].rsplit("-", 1)[1],
                               project_tag=bucket["tags"]["DavDeployProject"], static_site=True,
                               domain_certificate=True)


@pytest.mark.parametrize("phase", ["request", "attach"])
def test_the_session_reaches_only_the_tenants_tagged_certificates(phase):
    document = plan(phase)
    scope = _scope(document)
    result = build_nova_apply_access_policy(document, account_id=ACCOUNT, region="us-east-1", blueprint_scope=scope)
    targets = static_site_simulation_targets(result.document, role_arn=ROLE)
    certificate = next(item for item in result.document["Statement"]
                       if item.get("Resource") == f"arn:aws:acm:us-east-1:{ACCOUNT}:certificate/*")

    assert len(json.dumps(result.document, separators=(",", ":"))) <= 2048
    assert certificate["Condition"] == {"StringEquals": {"aws:ResourceTag/DavDeployProject": scope.project_tag}}
    assert targets is not None and any(resource.startswith("arn:aws:acm:") for resource, *_ in targets)


@pytest.mark.parametrize("phase", ["request", "attach"])
def test_the_runners_proposal_scope_gets_the_same_session(phase):
    """The runner passes only the proposal's flags; static_site comes from the plan's changes."""
    document, scope = plan(phase), _scope(plan(phase))
    flags = proposal_blueprint_flags({item.resource_type for item in proposal(phase).resources})
    runner = BlueprintApplyScope(name_suffix=scope.name_suffix, project_tag=scope.project_tag, **flags)

    assert build_nova_apply_access_policy(document, account_id=ACCOUNT, region="us-east-1",
                                          blueprint_scope=runner).document == build_nova_apply_access_policy(
        document, account_id=ACCOUNT, region="us-east-1", blueprint_scope=scope).document


def test_the_session_refuses_an_alias_its_certificate_does_not_cover():
    document = plan("attach")
    change(document, "aws_cloudfront_distribution.site")["change"]["after"]["aliases"] = ["shop.example.com"]

    with pytest.raises(NovaApplyAccessPolicyError):
        build_nova_apply_access_policy(document, account_id=ACCOUNT, region="us-east-1",
                                       blueprint_scope=_scope(plan("attach")))


def test_the_ceiling_patterns_match_exactly_the_certificate_actions():
    import fnmatch

    matched = {action for action in ACM_ACTIONS
               if any(fnmatch.fnmatchcase(action, pattern) for pattern in ACM_CEILING_PATTERNS)}

    assert matched == ACM_CERTIFICATE_ACTIONS | {"acm:ListCertificates", "acm:RequestCertificate"}


STATE = json.dumps({"resources": [
    {"mode": "managed", "type": "aws_acm_certificate", "instances": [{"attributes": {
        "domain_name": HOST, "status": "PENDING_VALIDATION", "domain_validation_options": [{
            "domain_name": HOST, "resource_record_name": "_abc.calc.davdeploy.tech.",
            "resource_record_type": "CNAME", "resource_record_value": "_xyz.acm-validations.aws."}]}}]},
    {"mode": "managed", "type": "aws_cloudfront_distribution", "instances": [{"attributes": {
        "domain_name": "d1abc.cloudfront.net", "aliases": []}}]},
]})


def test_the_stored_state_gives_the_records_to_add():
    status = custom_domain_state(STATE, HOST)

    assert [(item.name, item.value) for item in status.records()] == [
        ("_abc.calc.davdeploy.tech", "_xyz.acm-validations.aws"), (HOST, "d1abc.cloudfront.net")]
    assert not status.attached and status.certificate_status == "PENDING_VALIDATION"
    assert custom_domain_state(None, HOST).records() == []


def test_a_record_is_published_only_when_public_dns_answers_its_value():
    record = DnsRecord("_abc.calc.davdeploy.tech", "CNAME", "_xyz.acm-validations.aws", "p")

    assert record_published(record, lambda name: ["_xyz.acm-validations.aws."])
    assert not record_published(record, lambda name: ["other.example.com."])

    def broken(name):
        raise OSError("offline")

    assert not record_published(record, broken)


def test_a_teardown_without_the_certificate_keeps_the_domain_scope():
    document = deepcopy(plan("attach"))
    document["resource_changes"] = [item for item in document["resource_changes"]
                                    if item["type"] != "aws_acm_certificate"]
    assert not proposal_blueprint_flags({item["type"] for item in document["resource_changes"]})["domain_certificate"]
    assert proposal_blueprint_flags({item.resource_type for item in proposal("attach").resources})[
        "domain_certificate"]


CERTIFICATE = f"arn:aws:acm:us-east-1:{ACCOUNT}:certificate/0f6e1f6e-1111-4222-8333-944455556666"


def _teardown_state(**certificate) -> dict:
    values = {"arn": CERTIFICATE, "domain_name": HOST, "tags_all": {"DavDeployManagedBy": "davdeploy"}}
    values.update(certificate)
    return {"values": {"root_module": {"resources": [
        {"mode": "managed", "type": "aws_acm_certificate", "values": values},
        {"mode": "managed", "type": "aws_acm_certificate_validation", "values": {"certificate_arn": CERTIFICATE}},
    ]}}}


def test_teardown_records_the_certificate_and_confirms_it_is_gone():
    from botocore.exceptions import ClientError
    from davdeploy.nova_teardown import blueprint_resources, verify_blueprint_teardown

    resources = blueprint_resources(_teardown_state(), account_id=ACCOUNT, name_suffix="a" * 20)
    assert resources.certificates == (CERTIFICATE,)

    class Acm:
        def __init__(self, code):
            self.code = code

        def describe_certificate(self, CertificateArn):
            if self.code:
                raise ClientError({"Error": {"Code": self.code}}, "DescribeCertificate")
            return {"Certificate": {"CertificateArn": CertificateArn}}

    common = {"dynamodb": None, "s3": None, "sqs": None, "lambda_client": None, "iam": None,
              "expected_bucket_owner": ACCOUNT}
    gone = verify_blueprint_teardown(resources, acm=Acm("ResourceNotFoundException"), **common)
    left = verify_blueprint_teardown(resources, acm=Acm(None), **common)
    assert not gone.get("survivors") and [item["kind"] for item in left["survivors"]] == ["certificate"]


@pytest.mark.parametrize("change", [{"arn": "arn:aws:acm:us-east-1:111122223333:certificate/" + "0" * 36},
                                    {"tags_all": {}}])
def test_teardown_refuses_a_foreign_certificate(change):
    from davdeploy.nova_teardown import NovaTeardownError, blueprint_resources

    with pytest.raises(NovaTeardownError):
        blueprint_resources(_teardown_state(**change), account_id=ACCOUNT, name_suffix="a" * 20)


def test_the_plan_session_reads_only_this_accounts_certificates():
    from davdeploy.nova_plan_access import build_nova_plan_access_policy

    policy = build_nova_plan_access_policy(proposal("attach"), account_id=ACCOUNT, region="us-east-1")
    text = json.dumps(policy.document)
    deny = next(item for item in policy.document["Statement"] if "NotResource" in item)

    assert f"arn:aws:acm:us-east-1:{ACCOUNT}:certificate/*" in deny["NotResource"]
    assert "acm:DescribeCertificate" in text and "acm:RequestCertificate" not in text


class _Revision:
    def __init__(self, hostname):
        self.content = {"target": {"custom_domain": hostname, "environment_id": "env", "account_id": ACCOUNT,
                                   "region": "us-east-1"}}


def _service(state, published):
    from davdeploy.service import ProductService

    service = ProductService.__new__(ProductService)
    service._environment_state = lambda organization_id, project_id, target: state
    service.dns_record_published = lambda record: published(record)
    return service


class _Principal:
    organization_id = "org"


class _Plan:
    project_id = "project"


@pytest.mark.parametrize("published,state,attach", [
    (lambda record: False, STATE, False),
    (lambda record: record.name.startswith("_abc"), STATE, True),
    (lambda record: True, None, False),
])
def test_the_hostname_attaches_once_its_validation_record_resolves(published, state, attach):
    service = _service(state, published)
    binding = service._custom_domain_binding(_Principal(), _Revision(HOST), _Plan(), {})

    assert binding == CustomDomainBinding(HOST, attach=attach)


def test_an_attached_hostname_stays_attached_without_a_dns_check():
    attached = json.loads(STATE)
    attached["resources"][1]["instances"][0]["attributes"]["aliases"] = [HOST]

    def unreachable(record):
        raise AssertionError("no DNS check once attached")

    service = _service(json.dumps(attached), unreachable)
    assert service._custom_domain_binding(_Principal(), _Revision(HOST), _Plan(), {}).attach


def test_the_constraint_sets_and_removes_the_hostname():
    from davdeploy.service import ProductService

    target, constraints = {}, {}
    ProductService._apply_custom_domain_constraint({"custom_domain": "Calc.DavDeploy.Tech"}, target, constraints)
    assert target["custom_domain"] == constraints["custom_domain"] == HOST
    ProductService._apply_custom_domain_constraint({"custom_domain": ""}, target, constraints)
    assert "custom_domain" not in target and "custom_domain" not in constraints
    with pytest.raises(CustomDomainError):
        ProductService._apply_custom_domain_constraint({"custom_domain": "*.example.com"}, target, constraints)


def test_publishing_the_record_makes_the_next_plan_a_new_request():
    from davdeploy.nova_custom_domain import bound_custom_domain

    before, after = {}, {}
    _service(STATE, lambda record: False)._bind_custom_domain(_Principal(), _Revision(HOST), _Plan(), before)
    _service(STATE, lambda record: True)._bind_custom_domain(_Principal(), _Revision(HOST), _Plan(), after)

    assert before["custom_domain"] == {"hostname": HOST, "attach": False}
    assert after["custom_domain"] == {"hostname": HOST, "attach": True}
    assert bound_custom_domain(after) == CustomDomainBinding(HOST, attach=True)
    assert bound_custom_domain({}) is None

    untouched: dict = {}
    service = _service(None, lambda record: True)
    revision = _Revision(HOST)
    revision.content["target"].pop("custom_domain")
    service._bind_custom_domain(_Principal(), revision, _Plan(), untouched)
    assert untouched == {}


def test_a_star_probe_accepts_only_iams_own_resource_template():
    from davdeploy.nova_apply_role_profile import _same_resource

    assert _same_resource("arn:${Partition}:acm:$region:${Account}:certificate/*", "*")
    assert _same_resource("*", "*")
    assert not _same_resource("arn:aws:acm:us-east-1:111122223333:certificate/*", "*")
    assert not _same_resource("arn:${Partition}:acm:$region:${Account}:certificate/*",
                              f"arn:aws:acm:us-east-1:{ACCOUNT}:certificate/probe")


def test_certificate_requests_are_probed_against_star_with_the_tenant_tag():
    scope = _scope(plan("request"))
    document = build_nova_apply_access_policy(plan("request"), account_id=ACCOUNT, region="us-east-1",
                                              blueprint_scope=scope).document
    targets = static_site_simulation_targets(document, role_arn=ROLE)
    star = [(actions, context) for resource, actions, context in targets
            if resource == "*" and "acm:RequestCertificate" in actions]
    assert star == [(frozenset({"acm:ListCertificates", "acm:RequestCertificate"}),
                     {"aws:RequestTag/DavDeployProject": scope.project_tag})]


def test_cloudfront_may_read_the_certificate_it_is_given_as_the_caller():
    from fnmatch import fnmatchcase

    from davdeploy.nova_apply_access import ACM_CEILING_PATTERNS, ACM_CERTIFICATE_ACTIONS

    assert "acm:GetCertificate" in ACM_CERTIFICATE_ACTIONS
    assert any(fnmatchcase("acm:GetCertificate", pattern) for pattern in ACM_CEILING_PATTERNS)
    document = build_nova_apply_access_policy(plan("attach"), account_id=ACCOUNT, region="us-east-1",
                                              blueprint_scope=_scope(plan("attach"))).document
    assert any("acm:GetCertificate" in actions
               for _, actions, _ in static_site_simulation_targets(document, role_arn=ROLE))


def test_acm_may_use_its_managed_key_as_the_caller_when_cloudfront_checks_the_certificate():
    """CloudFront rejected the certificate (InvalidViewerCertificate) while ACM's
    kms:DescribeKey, then kms:CreateGrant, on alias/aws/acm was denied by the
    session's NotResource deny."""
    from davdeploy.nova_apply_access import build_nova_apply_role_policy

    document = build_nova_apply_access_policy(plan("attach"), account_id=ACCOUNT, region="us-east-1",
                                              blueprint_scope=_scope(plan("attach"))).document
    deny = next(item for item in document["Statement"] if item["Effect"] == "Deny" and "NotAction" in item)
    assert "kms:*" in deny["NotAction"]
    # It then grants CloudFront use of that key (CreateGrant, denied the same way before).
    assert any({"kms:CreateGrant", "kms:DescribeKey"} <= set(item["Action"])
               for item in document["Statement"] if item["Effect"] == "Allow")
    # The ceiling allows the read only through ACM, of its own managed key.
    ceiling = build_nova_apply_role_policy(ROLE)["Statement"]
    assert {"Effect": "Allow", "Action": ["kms:CreateGrant", "kms:DescribeKey"], "Resource": "*", "Condition": {
        "StringLike": {"kms:ViaService": "acm.*.amazonaws.com"},
        "ForAnyValue:StringEquals": {"kms:ResourceAliases": "alias/aws/acm"}}} in ceiling
    probes = static_site_simulation_targets(document, role_arn=ROLE)
    assert any({"kms:CreateGrant", "kms:DescribeKey"} <= actions
               and context.get("kms:ViaService") == "acm.us-east-1.amazonaws.com"
               for _, actions, context in probes)


def _state(aliases=None):
    from davdeploy.nova_custom_domain import custom_domain_state

    document = json.loads(STATE)
    if aliases is not None:
        document["resources"][1]["instances"][0]["attributes"]["aliases"] = aliases
    return custom_domain_state(json.dumps(document), HOST)


@pytest.mark.parametrize("aliases,published,serves,stage", [
    ([HOST], True, True, "ATTACHED"),
    # A failed attach apply can leave the alias in state; the site is not served.
    ([HOST], True, False, "ATTACHING"),
    (None, True, False, "READY_TO_ATTACH"),
    (None, False, False, "AWAITING_DNS"),
    (None, None, False, "DEPLOY_TO_REQUEST_CERTIFICATE"),
])
def test_the_stage_says_attached_only_when_the_hostname_serves_https(aliases, published, serves, stage):
    from davdeploy.nova_custom_domain import custom_domain_stage

    assert custom_domain_stage(_state(aliases), published, lambda hostname: serves) == stage


def test_serving_https_needs_a_certificate_naming_the_hostname():
    from davdeploy.nova_custom_domain import serves_https

    assert serves_https(HOST, lambda hostname: [HOST, f"www.{HOST}"])
    assert not serves_https(HOST, lambda hostname: ["dvvfaifhx4jg5.cloudfront.net", "*.cloudfront.net"])

    def refused(hostname):
        raise OSError("connection refused")

    assert not serves_https(HOST, refused)


@pytest.mark.parametrize("stage,shown", [("ATTACHED", "ISSUED"), ("ATTACHING", "PENDING_VALIDATION"),
                                         ("READY_TO_ATTACH", "PENDING_VALIDATION")])
def test_an_attached_hostname_reports_its_certificate_issued(stage, shown):
    """State keeps the request-time PENDING_VALIDATION; only serving the hostname proves issuance."""
    from davdeploy.nova_custom_domain import reported_certificate_status

    status = _state([HOST])
    assert status.certificate_status == "PENDING_VALIDATION"
    assert reported_certificate_status(status, stage) == shown
