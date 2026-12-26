"""The static website blueprint, from compiled proposal to policy and price.

The fixtures are a real Terraform 1.14.7 / AWS provider 5.100.0 plan of the
compiled blueprint (a local replay of the hosted plan runner).
"""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest
from davdeploy.generated_deployment_contract import (
    GeneratedDeploymentProposal,
    WorkloadRequirements,
)
from davdeploy.generated_plan_static_site_policy import (
    DISTRIBUTION_ADDRESS,
    check_static_site_blueprint,
    static_site_shape_valid,
)
from davdeploy.nova_blueprints import BlueprintContext, BlueprintSelection, compile_blueprint
from davdeploy.nova_static_site_blueprint import (
    StaticSiteBinding,
    comment_digest,
    static_site_publish_block,
)

FIXTURES = Path(__file__).parent / "fixtures" / "static-website"
ACCOUNT = "654654474502"
DIGEST = "sha256:d736603de4ba8a3eb33dce5362e2d274cd48551d4f1ad46a346afd3537e555e0"
SELECTION = BlueprintSelection(blueprint="static-website-v1", rationale="A public site.")


def plan() -> dict:
    return json.loads((FIXTURES / "plan.json").read_text())


def proposal() -> GeneratedDeploymentProposal:
    return GeneratedDeploymentProposal.model_validate_json((FIXTURES / "proposal.json").read_text())


def resources(document: dict) -> tuple[dict, ...]:
    return tuple(document["planned_values"]["root_module"]["resources"])


def values(document: dict, address: str) -> dict:
    return next(item for item in resources(document) if item["address"] == address)["values"]


def site(**overrides) -> StaticSiteBinding:
    fields = {"manifest_digest": DIGEST, "file_count": 4, "site_bytes": 12000, "index_sha256": "e" * 64,
              "not_found_page": False}
    fields.update(overrides)
    return StaticSiteBinding(**fields)


def context(**overrides) -> BlueprintContext:
    fields = {
        "account_id": "123456789012", "region": "us-east-1", "project_id": "project-one",
        "revision_id": "revision-1", "context_sha256": "a" * 64, "artifact_sha256": "b" * 64,
        "requirements": WorkloadRequirements(region="us-east-1", monthly_budget_minor=5000),
        "required_capabilities": (), "organization_id": "org", "environment_id": None,
        "connection_id": "3964addb-9f00-4c87-b829-2c3cd3b0b48c", "static_site": site(),
    }
    fields.update(overrides)
    return BlueprintContext(**fields)


def test_the_blueprint_compiles_a_private_bucket_behind_one_distribution():
    result = compile_blueprint(SELECTION, context())

    assert result == compile_blueprint(SELECTION, context())
    assert sorted(r.resource_type for r in result.resources) == sorted([
        "aws_s3_bucket", "aws_s3_bucket_ownership_controls", "aws_s3_bucket_public_access_block",
        "aws_s3_bucket_server_side_encryption_configuration", "aws_s3_bucket_policy",
        "aws_cloudfront_origin_access_control", "aws_cloudfront_distribution",
    ])
    distribution = next(r for r in result.resources if r.resource_type == "aws_cloudfront_distribution")
    assert comment_digest(distribution.arguments["comment"]) == DIGEST
    assert distribution.arguments["custom_error_response"][0]["response_page_path"] == "/index.html"
    with_404 = compile_blueprint(SELECTION, context(static_site=site(not_found_page=True)))
    page = next(r for r in with_404.resources if r.resource_type == "aws_cloudfront_distribution")
    assert page.arguments["custom_error_response"][0]["response_code"] == 404


@pytest.mark.parametrize("overrides", [
    {"static_site": None},
    {"required_capabilities": ("relational_data",)},
    {"region": "us-west-2", "requirements": WorkloadRequirements(region="us-west-2", monthly_budget_minor=5000)},
])
def test_a_static_blueprint_needs_its_verified_site_alone_in_us_east_1(overrides):
    with pytest.raises(ValueError):
        compile_blueprint(SELECTION, context(**overrides))


def test_the_publish_step_publishes_the_approved_site_after_its_bucket_and_distribution():
    block = static_site_publish_block(proposal())

    assert block is not None
    command = block["provisioner"][0]["local-exec"]["command"]
    assert command == ("python3.12 -m davdeploy.static_site_archive customer-site.tar "
                       f"${{aws_s3_bucket.site_bucket.bucket}} {DIGEST} ${{aws_cloudfront_distribution.site.id}}")
    assert block["triggers_replace"][0] == DIGEST
    assert set(block["depends_on"]) == {"aws_s3_bucket.site_bucket", "aws_s3_bucket_policy.site_policy",
                                        "aws_cloudfront_distribution.site"}


def _configuration(value: GeneratedDeploymentProposal) -> dict:
    return {"resource": {"terraform_data": {"static_site_publish": static_site_publish_block(value)}}}


def _codes(findings) -> set[tuple[str, str]]:
    return {(severity, code) for severity, code, *_ in findings}


def test_policy_leaves_only_reviews_for_the_exact_plan_and_its_own_publish():
    document, value = plan(), proposal()
    findings = check_static_site_blueprint(document, resources(document), account_id=ACCOUNT, proposal=value,
                                           trusted_configuration=_configuration(value))

    assert {severity for severity, *_rest in findings} == {"review"}
    assert static_site_shape_valid(document, resources(document))


def _tamper(path: str, change) -> dict:
    document = deepcopy(plan())
    change(values(document, path))
    return document


@pytest.mark.parametrize("address,change,code", [
    (DISTRIBUTION_ADDRESS, lambda v: v.update(aliases=["shop.example.com"]), "static_site_distribution_invalid"),
    (DISTRIBUTION_ADDRESS, lambda v: v.update(comment="anything"), "static_site_distribution_invalid"),
    (DISTRIBUTION_ADDRESS, lambda v: v["default_cache_behavior"][0].update(viewer_protocol_policy="allow-all"),
     "static_site_cache_behavior_invalid"),
    (DISTRIBUTION_ADDRESS, lambda v: v["default_cache_behavior"][0].update(
        allowed_methods=["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]),
     "static_site_cache_behavior_invalid"),
    (DISTRIBUTION_ADDRESS, lambda v: v["origin"][0].update(origin_path="/other"), "static_site_origin_invalid"),
    ("aws_s3_bucket.site_bucket", lambda v: v.update(bucket="someone-elses-bucket"), "static_site_bucket_invalid"),
    ("aws_s3_bucket_policy.site_policy", lambda v: v.update(policy=json.dumps({
        "Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": "*", "Action": "s3:GetObject",
                                                "Resource": "arn:aws:s3:::x/*"}]})),
     "static_site_bucket_policy_invalid"),
    ("aws_cloudfront_origin_access_control.site_access", lambda v: v.update(signing_behavior="never"),
     "static_site_access_control_invalid"),
])
def test_policy_denies_any_other_shape(address, change, code):
    document, value = _tamper(address, change), proposal()
    findings = check_static_site_blueprint(document, resources(document), account_id=ACCOUNT, proposal=value,
                                           trusted_configuration=_configuration(value))

    assert ("deny", code) in _codes(findings)
    assert not static_site_shape_valid(document, resources(document))


def test_policy_denies_a_publish_that_is_not_the_runners_own():
    document, value = plan(), proposal()
    configuration = _configuration(value)
    configuration["resource"]["terraform_data"]["static_site_publish"]["provisioner"][0]["local-exec"][
        "command"] += "; curl attacker.example"

    findings = check_static_site_blueprint(document, resources(document), account_id=ACCOUNT, proposal=value,
                                           trusted_configuration=configuration)
    assert ("deny", "static_site_publish_invalid") in _codes(findings)


def test_an_access_controlled_origin_passes_the_general_origin_check_only_when_signed_by_the_plan():
    from davdeploy.generated_plan_policy import PlanPolicyFinding, _check_cloudfront_origin_tls

    document = plan()
    findings: list[PlanPolicyFinding] = []
    _check_cloudfront_origin_tls(resources(document), findings, document)
    assert findings == []

    unsigned = deepcopy(document)
    distribution = next(item for item in unsigned["configuration"]["root_module"]["resources"]
                        if item["address"] == DISTRIBUTION_ADDRESS)
    distribution["expressions"]["origin"][0].pop("origin_access_control_id")
    _check_cloudfront_origin_tls(resources(unsigned), findings, unsigned)
    assert [finding.code for finding in findings] == ["cloudfront_origin_settings_unknown"]


def test_the_access_control_is_owned_only_through_its_one_distribution():
    from davdeploy.generated_plan_ownership import _origin_access_control_is_bound

    configuration = json.loads((FIXTURES / "main.tf.json").read_text())["resource"]
    arguments = configuration["aws_cloudfront_origin_access_control"]["site_access"]
    assert _origin_access_control_is_bound(configuration, "aws_cloudfront_origin_access_control", "site_access",
                                           arguments)
    second = deepcopy(configuration)
    second["aws_cloudfront_distribution"]["other"] = deepcopy(second["aws_cloudfront_distribution"]["site"])
    assert not _origin_access_control_is_bound(second, "aws_cloudfront_origin_access_control", "site_access",
                                               arguments)
    unused = deepcopy(configuration)
    unused["aws_cloudfront_distribution"]["site"]["origin"][0]["origin_access_control_id"] = "E2ABCDEF"
    assert not _origin_access_control_is_bound(unused, "aws_cloudfront_origin_access_control", "site_access",
                                               arguments)


class FakeStaticPriceList:
    """CloudFront rates per location, delegating everything else to the shared fake."""

    def __init__(self):
        from test_generated_plan_pricing import FakeS3PriceList

        self.other = FakeS3PriceList()

    def get_products(self, **kwargs):
        if kwargs["ServiceCode"] != "AmazonCloudFront":
            return self.other.get_products(**kwargs)
        filters = {item["Field"]: item["Value"] for item in kwargs["Filters"]}
        location = filters.get("location") or filters["fromLocation"]
        if filters["productFamily"] == "Data Transfer":
            unit = "GB"
            tiers = [("0", "10240", "0.110" if location == "Middle East" else "0.085"), ("10240", "Inf", "0.020")]
        else:
            unit, tiers = "Requests", [("0", "Inf", "0.0000012" if location in {"Europe", "Middle East"}
                                        else "0.0000010")]
        sku = f"cf-{filters['productFamily']}-{location}".replace(" ", "-")
        product = {
            "product": {"sku": sku, "productFamily": filters["productFamily"],
                        "attributes": {key: value for key, value in filters.items() if key != "productFamily"}},
            "serviceCode": "AmazonCloudFront", "publicationDate": "2026-11-13T12:00:00Z",
            "terms": {"OnDemand": {"offer": {"sku": sku, "effectiveDate": "2026-11-01T00:00:00Z", "priceDimensions": {
                f"d{index}": {"beginRange": begin, "endRange": end, "unit": unit, "pricePerUnit": {"USD": price}}
                for index, (begin, end, price) in enumerate(tiers)
            }}}},
        }
        return {"PriceList": [json.dumps(product)]}


def _context():
    from davdeploy.generated_plan_pricing import TrustedPlanPricingContext, _canonical_digest

    revision = {"target": {"provider": "aws", "region": "us-east-1"},
                "summary": {"selected_profile": "aws-s3-cloudfront-static"},
                "application_analysis": {"workload_spec": {"monthly_budget_usd": 50}}}
    return TrustedPlanPricingContext.from_persisted_revision(revision, expected_sha256=_canonical_digest(revision))


def test_an_unsized_static_site_is_priced_at_its_worst_location_with_davdeploy_bounds():
    from davdeploy.generated_plan_pricing import (
        AwsPriceListCatalog,
        evaluate_generated_plan_pricing,
        pricing_evidence_is_approval_eligible,
    )
    from test_generated_plan_pricing import CAPTURED_AT

    context = _context()
    assert context.usage_assumptions["monthly_internet_egress_gb"] == {"minimum": 0, "maximum": 0}
    evidence = evaluate_generated_plan_pricing(
        plan(), trusted_context=context,
        catalog=AwsPriceListCatalog(FakeStaticPriceList(), cache_ttl_seconds=0), captured_at=CAPTURED_AT,
    )

    assert evidence.status.value == "COMPLETE", [item.code for item in evidence.findings]
    cloudfront = {line.description: line for line in evidence.lines if line.resource_type == "aws_cloudfront_distribution"}
    transfer = cloudfront["Amazon CloudFront data transfer out (price class 100)"]
    requests = cloudfront["Amazon CloudFront HTTPS requests (price class 100)"]
    assert (transfer.unit_price_usd, transfer.quantity_max, transfer.monthly_cost_max_minor) == ("0.110", 50, 550)
    assert (requests.unit_price_usd, requests.quantity_max, requests.monthly_cost_max_minor) == ("0.0000012", 2_000_000, 240)
    assert evidence.monthly_low_minor == 0
    assert pricing_evidence_is_approval_eligible(evidence.as_manifest_document(), trusted_context=context, now=CAPTURED_AT)


def test_cloudfront_outside_the_blueprint_stays_unpriced():
    from davdeploy.generated_plan_pricing import (
        AwsPriceListCatalog,
        evaluate_generated_plan_pricing,
    )
    from test_generated_plan_pricing import CAPTURED_AT

    document = _tamper(DISTRIBUTION_ADDRESS, lambda v: v.update(aliases=["shop.example.com"]))
    evidence = evaluate_generated_plan_pricing(
        document, trusted_context=_context(),
        catalog=AwsPriceListCatalog(FakeStaticPriceList(), cache_ttl_seconds=0), captured_at=CAPTURED_AT,
    )
    assert "cloudfront_distribution_unpriced" in {item.code for item in evidence.findings}


def test_plan_access_reads_only_this_accounts_cloudfront_and_the_site_bucket():
    from davdeploy.nova_plan_access import build_nova_plan_access_policy

    value = proposal()
    policy = build_nova_plan_access_policy(value, account_id=ACCOUNT, region="us-east-1")
    document = json.loads(policy.document) if isinstance(policy.document, str) else policy.document
    allow = next(item for item in document["Statement"] if item["Effect"] == "Allow")
    assert {"cloudfront:GetDistribution", "cloudfront:GetOriginAccessControl"} <= set(allow["Action"])
    assert not any(action.startswith(("cloudfront:Create", "cloudfront:Update", "s3:Put"))
                   for action in allow["Action"])
    text = json.dumps(document)
    assert f"arn:aws:cloudfront::{ACCOUNT}:distribution/*" in text
    assert f"arn:aws:s3:::davdeploy-{ACCOUNT}-" in text


def test_plan_access_refuses_cloudfront_outside_the_blueprint():
    from davdeploy.nova_plan_access import NovaPlanAccessError, build_nova_plan_access_policy

    value = proposal()
    other = value.model_copy(update={"resources": [
        item if item.resource_type != "aws_cloudfront_distribution"
        else item.model_copy(update={"arguments": {**item.arguments, "comment": "a plain CDN"}})
        for item in value.resources
    ]})
    with pytest.raises(NovaPlanAccessError):
        build_nova_plan_access_policy(other, account_id=ACCOUNT, region="us-east-1")
