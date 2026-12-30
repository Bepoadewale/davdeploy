"""A container service's own hostname: a CloudFront distribution in front of its ECS Express endpoint.

The plan fixtures are real ``terraform show -json`` output (AWS provider 6.75.0) of the web
service with ``app.davdeploy.tech``, first requesting the certificate and then attaching it
(us-east-1), and of the PostgreSQL service with a cache, attaching it in eu-west-1, where the
certificate comes from CloudFront's us-east-1 provider.
"""

from __future__ import annotations

import itertools
import json
from copy import deepcopy
from pathlib import Path

import pytest
from davdeploy.generated_deployment_contract import (
    GeneratedDeploymentProposal,
    WorkloadRequirements,
    terraform_resource_blocks,
)
from davdeploy.generated_plan_container_policy import (
    CERTIFICATE_ADDRESS,
    EDGE_ADDRESS,
    check_container_blueprint,
    container_blueprint_shape_valid,
)
from davdeploy.generated_plan_ownership import PlanOwnershipScope, _untagged_relationship_is_bound
from davdeploy.generated_plan_pricing import (
    AwsPriceListCatalog,
    TrustedPlanPricingContext,
    _canonical_digest,
    evaluate_generated_plan_pricing,
)
from davdeploy.nova_apply_access import (
    BlueprintApplyScope,
    NovaApplyAccessPolicyError,
    _container_scope_policy,
    blueprint_apply_access_policy,
    build_nova_apply_access_policy,
    container_simulation_targets,
    proposal_blueprint_flags,
)
from davdeploy.nova_blueprints import BlueprintContext, BlueprintSelection, compile_blueprint
from davdeploy.nova_container_blueprint import ContainerImageBinding, container_resources
from davdeploy.nova_container_image_push import container_image_push_block
from davdeploy.nova_custom_domain import CustomDomainBinding
from davdeploy.nova_plan_access import build_nova_plan_access_policy
from davdeploy.nova_teardown import NovaTeardownError, blueprint_resources
from davdeploy.service import _trusted_apply_access_fields
from test_container_cache_blueprint import _CachePriceList
from test_generated_plan_pricing import CAPTURED_AT, FakeBatchPriceList
from test_static_website_blueprint import FakeStaticPriceList

FIXTURES = Path(__file__).parent / "fixtures" / "container-domain"
ACCOUNT = "654654474502"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-3964addb-9f00-4c87-b829-2c3cd3b0b48c"
DIGEST = "sha256:5109d629cc3514d8f76c678344bc5b5c77b18a32cb5be7bb73ed2f15a456a60b"
HOST = "app.davdeploy.tech"
ORIGIN = '${trimprefix(aws_ecs_express_gateway_service.service.ingress_paths[0].endpoint, "https://")}'
# variant: region
VARIANTS = {"request": "us-east-1", "attach": "us-east-1", "postgres-attach": "eu-west-1"}


def plan(variant: str) -> dict:
    return json.loads((FIXTURES / f"{variant}-plan.json").read_text())


def proposal(variant: str) -> GeneratedDeploymentProposal:
    return GeneratedDeploymentProposal.model_validate_json((FIXTURES / f"{variant}-proposal.json").read_text())


def config(variant: str) -> dict:
    return json.loads((FIXTURES / f"{variant}-config.json").read_text())


def resources(document: dict) -> tuple[dict, ...]:
    return tuple(document["planned_values"]["root_module"]["resources"])


def planned(document: dict, address: str) -> dict:
    return next(item for item in resources(document) if item["address"] == address)["values"]


def tag(document: dict) -> str:
    return planned(document, "aws_vpc.service_vpc")["tags"]["DavDeployProject"]


def suffix(document: dict) -> str:
    return planned(document, "aws_ecs_express_gateway_service.service")["service_name"].removeprefix("davdeploy-")


def _findings(variant: str, document: dict) -> set[tuple[str, str]]:
    value = proposal(variant)
    block = container_image_push_block(value)
    assert block is not None
    findings, _ = check_container_blueprint(
        document, resources(document), account_id=ACCOUNT, region=VARIANTS[variant], proposal=value,
        trusted_configuration={"resource": {"terraform_data": {"container_image_push": block[0]}}},
    )
    return {(severity, code) for severity, code, *_ in findings}


def _origin(document: dict) -> dict:
    edge = next(item for item in document["configuration"]["root_module"]["resources"]
                if item["address"] == EDGE_ADDRESS)
    return edge["expressions"]["origin"][0]["domain_name"]


# The blueprint.

def _context(*capabilities: str, attach: bool = False) -> BlueprintContext:
    return BlueprintContext(
        account_id="123456789012", region="us-east-1", project_id="project-one", revision_id="revision-1",
        context_sha256="a" * 64, artifact_sha256="b" * 64,
        requirements=WorkloadRequirements(region="us-east-1", monthly_budget_minor=8000),
        required_capabilities=capabilities, organization_id="org", environment_id=None,
        connection_id="3964addb-9f00-4c87-b829-2c3cd3b0b48c",
        container_image=ContainerImageBinding(DIGEST, 8000, "/healthz"), plan_run_id="run-1",
        custom_domain=CustomDomainBinding(HOST, attach=attach),
    )


def _service(*, domain=None, **options) -> list[dict]:
    return container_resources(account_id="123456789012", region="us-east-1", connection_id="c" * 36,
                               name="davdeploy-" + "0" * 20, image=ContainerImageBinding(DIGEST, 8000, "/healthz"),
                               cpu=256, memory_mb=512, custom_domain=domain, **options)


def test_without_a_hostname_there_is_no_distribution():
    assert not {item["resource_type"] for item in _service()} & {"aws_cloudfront_distribution",
                                                               "aws_acm_certificate"}


def test_the_distribution_uses_cloudfronts_certificate_until_the_hostname_is_validated():
    by_id = {item["resource_id"]: item for item in _service(domain=CustomDomainBinding(HOST))}
    edge = by_id["service-edge"]["arguments"]
    assert edge["viewer_certificate"] == [{"cloudfront_default_certificate": True}] and "aliases" not in edge
    assert by_id["edge-certificate"]["arguments"]["domain_name"] == HOST
    # Provider 6.x computes the export choice unless the blueprint sets it.
    assert by_id["edge-certificate"]["arguments"]["options"][0]["export"] == "DISABLED"
    assert "edge-certificate-ready" not in by_id
    attached = {item["resource_id"]: item for item in _service(domain=CustomDomainBinding(HOST, attach=True))}
    assert attached["service-edge"]["arguments"]["aliases"] == [HOST]
    assert attached["service-edge"]["depends_on"] == ["edge-certificate-ready"]


def test_the_origin_compiles_to_the_services_own_endpoint_host():
    value = proposal("attach")
    blocks = terraform_resource_blocks(value, expected_account_id=ACCOUNT, region="us-east-1")
    origin = blocks["aws_cloudfront_distribution"]["service_edge"]["origin"][0]
    assert origin["domain_name"] == ORIGIN
    assert origin["custom_origin_config"][0]["origin_protocol_policy"] == "https-only"


@pytest.mark.parametrize(
    "options",
    [
        {"identity": True},
        {"worker_enabled": True, "worker_boundary": "arn:aws:iam::123456789012:policy/b"},
    ],
)
def test_a_hostname_with_sign_in_or_jobs_is_refused_by_the_compiler(options):
    with pytest.raises(ValueError, match="custom domain"):
        _service(domain=CustomDomainBinding(HOST), **options)


def test_the_compiled_proposal_tells_the_customer_what_to_point_at_it():
    compiled = compile_blueprint(BlueprintSelection(blueprint="container-web-service-v1", memory_mb=512,
                                                    rationale="hostname"), _context(attach=True))
    assert any(HOST in line and "CNAME" in line for line in compiled.limitations)


# The plan policy.

@pytest.mark.parametrize("variant", VARIANTS)
def test_policy_leaves_only_reviews_for_each_real_plan(variant):
    assert {severity for severity, _ in _findings(variant, plan(variant))} == {"review"}
    document = plan(variant)
    assert container_blueprint_shape_valid(document, resources(document), region=VARIANTS[variant])


def _tampered(change) -> set[tuple[str, str]]:
    document = plan("attach")
    change(document)
    return _findings("attach", document)


def test_policy_denies_an_origin_other_than_the_services_own_endpoint():
    def elsewhere(document):
        _origin(document)["constant_value"] = "${aws_ecs_express_gateway_service.service.ingress_paths[0].endpoint}"
    assert ("deny", "container_edge_invalid") in _tampered(elsewhere)

    def other_service(document):
        _origin(document)["references"] = ["aws_ecs_service.worker"]
    assert ("deny", "container_edge_invalid") in _tampered(other_service)


@pytest.mark.parametrize("field,value", [
    ("aliases", [HOST, "other.example.com"]),
    ("web_acl_id", "arn:aws:wafv2:us-east-1:654654474502:global/webacl/x/1"),
    ("comment", "someone else's distribution"),
])
def test_policy_denies_a_distribution_outside_the_blueprint(field, value):
    def change(document):
        planned(document, EDGE_ADDRESS)[field] = value
    assert ("deny", "container_edge_invalid") in _tampered(change)


def test_policy_denies_caching_or_a_plain_http_origin():
    def cached(document):
        planned(document, EDGE_ADDRESS)["default_cache_behavior"][0]["cache_policy_id"] = "other"
    assert ("deny", "container_edge_invalid") in _tampered(cached)

    def plain(document):
        planned(document, EDGE_ADDRESS)["origin"][0]["custom_origin_config"][0]["origin_protocol_policy"] = (
            "http-only")
    assert ("deny", "container_edge_invalid") in _tampered(plain)


def test_policy_denies_a_hostname_other_than_the_approved_one():
    def other(document):
        planned(document, CERTIFICATE_ADDRESS)["domain_name"] = "other.example.com"
    assert ("deny", "container_custom_domain_invalid") in _tampered(other)


def test_a_distribution_without_its_certificate_is_not_the_blueprint():
    document = plan("request")
    document["planned_values"]["root_module"]["resources"] = [
        item for item in resources(document) if item["address"] != CERTIFICATE_ADDRESS]
    assert ("deny", "container_inventory_unsupported") in _findings("request", document)


# Ownership of the certificate's validation, in any region.

def test_the_validation_may_use_only_cloudfronts_certificate_provider():
    configured = config("postgres-attach")["resource"]
    validation = configured["aws_acm_certificate_validation"]["edge_certificate_ready"]
    assert validation["provider"] == "aws.cloudfront_certificates"
    assert _untagged_relationship_is_bound(configured, "aws_acm_certificate_validation", validation)
    assert not _untagged_relationship_is_bound(configured, "aws_acm_certificate_validation",
                                               {**validation, "provider": "aws.other"})


# Pricing.

class _PriceList:
    def __init__(self):
        self.container, self.cache, self.cdn = FakeBatchPriceList(), _CachePriceList(), FakeStaticPriceList()

    def get_products(self, **kwargs):
        source = {"AmazonCloudFront": self.cdn, "AmazonElastiCache": self.cache}.get(kwargs["ServiceCode"],
                                                                                     self.container)
        return source.get_products(**kwargs)


@pytest.mark.parametrize("variant", ["request", "attach"])
def test_the_distribution_is_priced_with_the_service(variant):
    revision = {"target": {"provider": "aws", "region": "us-east-1"}, "summary": {"selected_profile": "aws-app-runner"},
                "architecture": {"required_capabilities": []},
                "application_analysis": {"workload_spec": {"monthly_budget_usd": 300}}}
    trusted = TrustedPlanPricingContext.from_persisted_revision(revision, expected_sha256=_canonical_digest(revision))
    evidence = evaluate_generated_plan_pricing(plan(variant), trusted_context=trusted,
                                               catalog=AwsPriceListCatalog(_PriceList(), cache_ttl_seconds=0),
                                               captured_at=CAPTURED_AT)
    assert evidence.status.value == "COMPLETE" and not evidence.findings
    edge = [line for line in evidence.lines if line.address == EDGE_ADDRESS]
    assert {line.description for line in edge} == {"Amazon CloudFront data transfer out (price class 100)",
                                                   "Amazon CloudFront HTTPS requests (price class 100)"}


# The deploy session.

def _scope(variant: str) -> BlueprintApplyScope:
    document, value = plan(variant), proposal(variant)
    return BlueprintApplyScope(name_suffix=suffix(document), project_tag=tag(document),
                               **proposal_blueprint_flags({item.resource_type for item in value.resources}))


@pytest.mark.parametrize("variant", VARIANTS)
def test_the_session_binds_the_distribution_and_certificate_to_the_tenant_within_the_sts_limit(variant):
    document, scope = plan(variant), _scope(variant)
    assert scope.container and scope.domain_certificate
    policy = build_nova_apply_access_policy(document, account_id=ACCOUNT, region=VARIANTS[variant],
                                            blueprint_scope=scope).document
    assert len(json.dumps(policy, sort_keys=True, separators=(",", ":"))) <= 2048
    tagged = {"StringEquals": {"aws:RequestTag/DavDeployProject": tag(document)}}
    assert {"Effect": "Allow", "Action": ["acm:RequestCertificate", "cloudfront:CreateDistribution"],
            "Resource": "*", "Condition": tagged} in policy["Statement"]
    assert {"Effect": "Allow", "Action": "acm:*", "Resource": f"arn:aws:acm:us-east-1:{ACCOUNT}:certificate/*",
            "Condition": {"StringEquals": {"aws:ResourceTag/DavDeployProject": tag(document)}}} in policy["Statement"]
    # The control plane rebuilds exactly the runner's policy from the trusted proposal.
    assert policy == blueprint_apply_access_policy(account_id=ACCOUNT, region=VARIANTS[variant],
                                                   scope=scope).document


def test_the_control_plane_keeps_the_domain_in_a_container_scope():
    """It rebuilds the runner's session from the trusted proposal, with the domain."""
    document, value = plan("attach"), proposal("attach")
    reported = build_nova_apply_access_policy(document, account_id=ACCOUNT, region="us-east-1",
                                              blueprint_scope=_scope("attach"))
    # The ownership scope the fixtures were planned under.
    ownership = PlanOwnershipScope(organization_id="org-signin", workspace_id="ws-signin",
                                   project_id="project-signin", plan_id="plan-signin", revision_id="revision-signin")
    flags = proposal_blueprint_flags({item.resource_type for item in value.resources})
    rebuilt = _trusted_apply_access_fields(
        {"status": "READY", "session_policy": reported.document}, account_id=ACCOUNT, region="us-east-1",
        ownership_scope=ownership, **flags, static_site=False)
    assert rebuilt["apply_access_policy_document"] == reported.document


def test_apply_access_refuses_a_distribution_outside_the_tenant():
    document = plan("attach")
    change = next(item for item in document["resource_changes"] if item["address"] == EDGE_ADDRESS)
    for field in ("tags", "tags_all"):
        if isinstance(change["change"]["after"].get(field), dict):
            change["change"]["after"][field]["DavDeployProject"] = "sha256:" + "f" * 64
    with pytest.raises(NovaApplyAccessPolicyError):
        build_nova_apply_access_policy(document, account_id=ACCOUNT, region="us-east-1",
                                       blueprint_scope=_scope("attach"))


def test_apply_access_refuses_an_alias_its_certificate_does_not_cover():
    document = plan("attach")
    change = next(item for item in document["resource_changes"] if item["address"] == EDGE_ADDRESS)
    change["change"]["after"]["aliases"] = ["other.example.com"]
    with pytest.raises(NovaApplyAccessPolicyError):
        build_nova_apply_access_policy(document, account_id=ACCOUNT, region="us-east-1",
                                       blueprint_scope=_scope("attach"))


@pytest.mark.parametrize("option", ["container_identity", "container_worker"])
def test_a_hostname_with_sign_in_or_jobs_is_an_invalid_scope(option):
    with pytest.raises(NovaApplyAccessPolicyError):
        BlueprintApplyScope(name_suffix="0" * 20, project_tag="sha256:" + "a" * 64, container=True,
                            domain_certificate=True, **{option: True})


@pytest.mark.parametrize("database,cache", list(itertools.product([False, True], repeat=2)))
def test_every_offered_combination_fits_in_the_longest_region(database, cache):
    scope = BlueprintApplyScope(name_suffix="0" * 20, project_tag="sha256:" + "a" * 64, container=True,
                                container_database=database, container_cache=cache, domain_certificate=True)
    policy = _container_scope_policy(account_id=ACCOUNT, region="ap-southeast-2", scope=scope)
    assert len(json.dumps(policy, sort_keys=True, separators=(",", ":"))) <= 2048


@pytest.mark.parametrize("variant", VARIANTS)
def test_the_session_is_probed_at_its_distribution_and_certificate(variant):
    document = plan(variant)
    policy = build_nova_apply_access_policy(document, account_id=ACCOUNT, region=VARIANTS[variant],
                                            blueprint_scope=_scope(variant)).document
    targets = container_simulation_targets(policy, role_arn=ROLE)
    assert targets is not None
    probed = {resource for resource, _actions, _context in targets}
    assert {f"arn:aws:cloudfront::{ACCOUNT}:distribution/{resource.rsplit('/', 1)[1]}"
            for resource in probed if ":distribution/" in resource} and any(":certificate/" in item for item in probed)
    create = next(context for resource, actions, context in targets if actions == {"cloudfront:CreateDistribution"})
    assert create == {"aws:RequestTag/DavDeployProject": tag(document)}


def test_a_domain_session_is_not_mistaken_for_a_plain_container():
    policy = build_nova_apply_access_policy(plan("attach"), account_id=ACCOUNT, region="us-east-1",
                                            blueprint_scope=_scope("attach")).document
    tampered = deepcopy(policy)
    tampered["Statement"][5]["Action"] = "ec2:*"
    assert container_simulation_targets(tampered, role_arn=ROLE) is None


# The plan session and teardown.

@pytest.mark.parametrize("variant", VARIANTS)
def test_the_plan_session_reads_the_distribution_and_certificate(variant):
    policy = build_nova_plan_access_policy(proposal(variant), account_id=ACCOUNT, region=VARIANTS[variant]).document
    encoded = json.dumps(policy, separators=(",", ":"))
    assert len(encoded) <= 2048
    assert f"arn:aws:cloudfront::{ACCOUNT}:distribution/*" in encoded
    assert f"arn:aws:acm:us-east-1:{ACCOUNT}:certificate/*" in encoded


def _state(variant: str, comment: str | None = None) -> dict:
    module = []
    for item in resources(plan(variant)):
        values = dict(item["values"])
        if item["type"] in {"aws_vpc", "aws_subnet", "aws_internet_gateway", "aws_route_table"}:
            prefix = {"aws_vpc": "vpc", "aws_subnet": "subnet", "aws_internet_gateway": "igw",
                      "aws_route_table": "rtb"}[item["type"]]
            values["id"] = f"{prefix}-{abs(hash(item['address'])) % 16**12:012x}"
        if item["type"] == "aws_cloudfront_distribution":
            values["id"] = "E2ABCDEFGHIJKL"
            values["comment"] = comment or values["comment"]
        if item["type"] == "aws_acm_certificate":
            values["arn"] = f"arn:aws:acm:us-east-1:{ACCOUNT}:certificate/12345678-1234-1234-1234-123456789012"
        module.append({"mode": item["mode"], "type": item["type"], "address": item["address"], "values": values})
    return {"values": {"root_module": {"resources": module}}}


def test_teardown_records_the_distribution_and_certificate():
    found = blueprint_resources(_state("attach"), account_id=ACCOUNT, name_suffix=suffix(plan("attach")))
    assert found.distributions == ("E2ABCDEFGHIJKL",)
    assert found.certificates == (f"arn:aws:acm:us-east-1:{ACCOUNT}:certificate/12345678-1234-1234-1234-123456789012",)


def test_teardown_refuses_another_tenants_distribution():
    with pytest.raises(NovaTeardownError):
        blueprint_resources(_state("attach", comment="davdeploy-ffffffffffffffffffff container service"),
                            account_id=ACCOUNT, name_suffix=suffix(plan("attach")))
