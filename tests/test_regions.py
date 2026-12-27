"""Blueprints deploy to eu-west-1 as well as us-east-1, with the per-region facts each needs."""

from __future__ import annotations

import json

import pytest
from davdeploy.generated_deployment_contract import WorkloadRequirements
from davdeploy.generated_plan_pricing import AwsPriceListCatalog, PlanPricingError
from davdeploy.generated_terraform_plan import GeneratedTerraformPlanRunner
from davdeploy.nova_apply_access import build_nova_apply_access_policy
from davdeploy.nova_blueprints import compile_blueprint
from davdeploy.nova_container_blueprint import ContainerImageBinding, container_resources
from davdeploy.nova_eks_blueprint import eks_resources
from davdeploy.nova_vm_blueprint import vm_resources
from davdeploy.regions import (
    CLOUDFRONT_ORIGIN_PREFIX_LISTS,
    SUPPORTED_REGIONS,
    regional_usage_type,
    require_supported,
)

from tests.test_container_web_service_blueprint import SELECTION, context
from tests.test_static_site_custom_domain import ACCOUNT, _scope, plan, proposal

IMAGE = ContainerImageBinding("sha256:" + "c" * 64, 8000, "/healthz")
CONNECTION = "3964addb-9f00-4c87-b829-2c3cd3b0b48c"


def test_the_supported_regions_each_have_their_cloudfront_origin_list():
    assert SUPPORTED_REGIONS == ("us-east-1", "eu-west-1")
    assert set(CLOUDFRONT_ORIGIN_PREFIX_LISTS) == set(SUPPORTED_REGIONS)
    with pytest.raises(ValueError, match="us-east-1 and eu-west-1; not ap-south-1"):
        require_supported("ap-south-1", "container")


def test_a_container_service_compiles_in_eu_west_1_in_its_own_zones_and_registry():
    result = compile_blueprint(SELECTION, context(
        region="eu-west-1", requirements=WorkloadRequirements(region="eu-west-1", monthly_budget_minor=8000)))
    text = json.dumps([item.model_dump(mode="json") for item in result.resources])
    zones = sorted(r.arguments["availability_zone"] for r in result.resources if r.resource_type == "aws_subnet")
    assert zones == ["eu-west-1a", "eu-west-1b"]
    assert "dkr.ecr.eu-west-1.amazonaws.com/" in text and "us-east-1" not in text


@pytest.mark.parametrize("build", [
    lambda region: vm_resources(account_id=ACCOUNT, region=region, connection_id=CONNECTION, name="davdeploy-x",
                                image=IMAGE, memory_mb=1024),
    lambda region: eks_resources(account_id=ACCOUNT, region=region, connection_id=CONNECTION, name="davdeploy-x",
                                 image=IMAGE),
])
def test_vms_and_clusters_admit_only_cloudfront_by_the_regions_own_list(build):
    text = json.dumps(build("eu-west-1"))
    assert "pl-4fa04526" in text and "pl-3b927c52" not in text
    with pytest.raises(ValueError):
        build("ap-south-1")


def test_container_resources_refuse_an_unsupported_region():
    with pytest.raises(ValueError):
        container_resources(account_id=ACCOUNT, region="sa-east-1", connection_id=CONNECTION, name="davdeploy-x",
                            image=IMAGE, cpu=256, memory_mb=512)


def test_price_list_usage_types_carry_the_regions_prefix():
    assert regional_usage_type("us-east-1", "RDS:GP3-Storage") == "RDS:GP3-Storage"
    assert regional_usage_type("us-east-1", "USE1-CachedData:Valkey") == "USE1-CachedData:Valkey"
    assert regional_usage_type("eu-west-1", "RDS:GP3-Storage") == "EU-RDS:GP3-Storage"
    assert regional_usage_type("eu-west-1", "USE1-CachedData:Valkey") == "EU-CachedData:Valkey"
    with pytest.raises(ValueError):
        regional_usage_type("ap-south-1", "RDS:GP3-Storage")


def test_the_price_lookup_asks_for_the_regions_usage_type():
    asked = []

    class Client:
        def get_products(self, **kwargs):
            asked.append(kwargs["Filters"])
            return {"PriceList": []}

    with pytest.raises(PlanPricingError):
        AwsPriceListCatalog(Client(), cache_ttl_seconds=0).cloudwatch_standard_alarm_metric_rate("eu-west-1")
    assert {"Type": "TERM_MATCH", "Field": "usagetype", "Value": "EU-CW:AlarmMonitorUsage"} in asked[0]
    with pytest.raises(PlanPricingError, match="not mapped"):
        AwsPriceListCatalog(Client(), cache_ttl_seconds=0).cloudwatch_standard_alarm_metric_rate("ap-south-1")


def test_a_sites_certificate_comes_from_us_east_1_whatever_the_plan_region():
    configuration = GeneratedTerraformPlanRunner._trusted_configuration(
        proposal("request"), "eu-west-1", ACCOUNT, "1.14.0")
    assert configuration["provider"] == {"aws": [
        {"region": "eu-west-1"}, {"alias": "cloudfront_certificates", "region": "us-east-1"}]}
    certificates = configuration["resource"]["aws_acm_certificate"]
    assert certificates and all(block["provider"] == "aws.cloudfront_certificates" for block in certificates.values())
    assert all("provider" not in block for block in configuration["resource"]["aws_s3_bucket"].values())
    # In us-east-1 nothing changes.
    same = GeneratedTerraformPlanRunner._trusted_configuration(proposal("request"), "us-east-1", ACCOUNT, "1.14.0")
    assert same["provider"] == {"aws": {"region": "us-east-1"}}
    assert all("provider" not in block for block in same["resource"]["aws_acm_certificate"].values())


def test_the_site_session_reaches_us_east_1_certificates_from_eu_west_1():
    document = plan("request")
    result = build_nova_apply_access_policy(document, account_id=ACCOUNT, region="eu-west-1",
                                            blueprint_scope=_scope(document))
    text = json.dumps(result.document)
    assert f"arn:aws:acm:us-east-1:{ACCOUNT}:certificate/*" in text and "acm:eu-west-1" not in text
