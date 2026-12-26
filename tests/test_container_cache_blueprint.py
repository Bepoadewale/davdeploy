"""The container blueprints' cache add-on: ElastiCache Serverless for Valkey.

The plan fixtures are real ``terraform show -json`` output (AWS provider 6.75.0)
of the web service, the PostgreSQL and the worker blueprints, each with the cache.
"""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import ClassVar

import pytest
from davdeploy.generated_deployment_contract import (
    GeneratedDeploymentProposal,
    WorkloadRequirements,
)
from davdeploy.generated_plan_container_policy import (
    CACHE_ADDRESS,
    CACHE_PARAMETER_ADDRESS,
    check_container_blueprint,
)
from davdeploy.nova_apply_access import (
    BlueprintApplyScope,
    NovaApplyAccessPolicyError,
    build_nova_apply_access_policy,
    build_nova_apply_container_policy,
    container_simulation_targets,
)
from davdeploy.nova_blueprints import BlueprintContext, BlueprintSelection, compile_blueprint
from davdeploy.nova_container_blueprint import ContainerImageBinding
from davdeploy.nova_container_image_push import container_image_push_block
from davdeploy.nova_teardown import (
    NovaTeardownError,
    blueprint_resources,
    verify_blueprint_teardown,
)

FIXTURES = Path(__file__).parent / "fixtures" / "container-cache"
ACCOUNT = "654654474502"
SUFFIX = "c17534630b5dfcafebe9"
NAME = f"davdeploy-{SUFFIX}"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-3964addb-9f00-4c87-b829-2c3cd3b0b48c"
DIGEST = "sha256:5109d629cc3514d8f76c678344bc5b5c77b18a32cb5be7bb73ed2f15a456a60b"
VARIANTS = ("web", "postgres", "worker")


def plan(variant: str) -> dict:
    return json.loads((FIXTURES / f"{variant}-plan.json").read_text())


def proposal(variant: str) -> GeneratedDeploymentProposal:
    return GeneratedDeploymentProposal.model_validate_json((FIXTURES / f"{variant}-proposal.json").read_text())


def resources(document: dict) -> tuple[dict, ...]:
    return tuple(document["planned_values"]["root_module"]["resources"])


def planned(document: dict, address: str) -> dict:
    return next(item for item in resources(document) if item["address"] == address)["values"]


def tag(document: dict) -> str:
    return planned(document, "aws_vpc.service_vpc")["tags"]["DavDeployProject"]


def _findings(variant: str, document: dict) -> set[tuple[str, str]]:
    value = proposal(variant)
    block = container_image_push_block(value)
    assert block is not None
    findings, _ = check_container_blueprint(
        document, resources(document), account_id=ACCOUNT, region="us-east-1", proposal=value,
        trusted_configuration={"resource": {"terraform_data": {"container_image_push": block[0]}}},
    )
    return {(severity, code) for severity, code, *_ in findings}


@pytest.mark.parametrize("variant", VARIANTS)
def test_policy_leaves_only_reviews_for_each_real_cache_plan(variant):
    assert {severity for severity, _ in _findings(variant, plan(variant))} == {"review"}


@pytest.mark.parametrize("variant", VARIANTS)
def test_the_general_checks_accept_the_cache_network_and_its_endpoint_parameter(variant):
    from davdeploy.generated_plan_policy import _check_redis_ingress, _check_ssm_parameters

    document = plan(variant)
    findings: list = []
    _check_redis_ingress(document, resources(document), findings)
    _check_ssm_parameters(resources(document), findings)
    assert findings == []


def _as_refreshed(document: dict) -> dict:
    """The worker plan as a re-plan sees it once the first apply created these from state."""
    document = deepcopy(document)
    role, task = planned(document, "aws_iam_role.task_role"), planned(document, "aws_ecs_task_definition.worker_task")
    access = planned(document, "aws_iam_role_policy.task_queue_access")
    role["inline_policy"] = [{"name": access["name"], "policy": access["policy"]}]
    definitions = json.loads(task["container_definitions"])
    definitions[0].update(mountPoints=[], portMappings=[], systemControls=[], volumesFrom=[])
    task["container_definitions"] = json.dumps(definitions)
    planned(document, CACHE_PARAMETER_ADDRESS)["key_id"] = ""
    planned(document, "aws_ecs_service.worker")["iam_role"] = "/aws-service-role/ecs.amazonaws.com/AWSServiceRoleForECS"
    return document


def test_a_replan_accepts_what_aws_reports_back_for_the_created_worker():
    document = _as_refreshed(plan("worker"))
    from davdeploy.generated_plan_policy import _check_ssm_parameters

    findings: list = []
    _check_ssm_parameters(resources(document), findings)
    assert findings == []
    assert {severity for severity, _ in _findings("worker", document)} == {"review"}


def test_the_worker_reaches_the_cache_only_inside_the_tenant_network():
    egress = planned(plan("worker"), "aws_security_group.worker_security")["egress"]
    assert sorted((rule["from_port"], rule["to_port"], tuple(rule["cidr_blocks"])) for rule in egress) == [
        (443, 443, ("0.0.0.0/0",)), (6379, 6380, ("10.206.0.0/16",))]

    document = plan("worker")
    planned(document, "aws_security_group.worker_security")["egress"][-1]["cidr_blocks"] = ["0.0.0.0/0"]
    assert ("deny", "container_worker_service_invalid") in _findings("worker", document)


def test_a_replan_still_refuses_another_inline_grant_or_container_setting():
    document = _as_refreshed(plan("worker"))
    planned(document, "aws_iam_role.task_role")["inline_policy"][0]["policy"] = json.dumps(
        {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": "*", "Resource": "*"}]})
    assert ("deny", "container_worker_role_invalid") in _findings("worker", document)

    document = _as_refreshed(plan("worker"))
    planned(document, "aws_ecs_service.worker")["iam_role"] = f"arn:aws:iam::{ACCOUNT}:role/someone-elses-role"
    assert ("deny", "container_worker_service_invalid") in _findings("worker", document)

    document = _as_refreshed(plan("worker"))
    task = planned(document, "aws_ecs_task_definition.worker_task")
    definitions = json.loads(task["container_definitions"])
    definitions[0]["portMappings"] = [{"containerPort": 22}]
    task["container_definitions"] = json.dumps(definitions)
    assert ("deny", "container_worker_task_invalid") in _findings("worker", document)


def test_a_secret_parameter_outside_the_container_blueprint_still_needs_encryption():
    from davdeploy.generated_plan_policy import _check_ssm_parameters

    parameter = {"type": "aws_ssm_parameter", "address": CACHE_PARAMETER_ADDRESS,
                 "values": {"type": "String", "tier": "Standard"}}
    findings: list = []
    _check_ssm_parameters((parameter,), findings)
    assert any(item.code == "ssm_parameter_secure_string_required" for item in findings)


def test_policy_denies_a_cache_without_its_usage_limits():
    document = plan("web")
    planned(document, CACHE_ADDRESS)["cache_usage_limits"] = []
    assert any(severity == "deny" for severity, _ in _findings("web", document))


def test_policy_denies_a_cache_reachable_from_outside_the_tenant_network():
    document = plan("web")
    group = planned(document, "aws_security_group.cache_security")
    group["ingress"][0]["cidr_blocks"] = ["0.0.0.0/0"]
    assert any(severity == "deny" for severity, _ in _findings("web", document))


def test_policy_denies_a_cache_parameter_holding_anything_but_the_endpoint():
    document = plan("worker")
    config = next(item for item in document["configuration"]["root_module"]["resources"]
                  if item["address"] == CACHE_PARAMETER_ADDRESS)
    config["expressions"]["value"] = {"constant_value": "attacker.example.com"}
    planned(document, CACHE_PARAMETER_ADDRESS)["value"] = "attacker.example.com"
    assert any(severity == "deny" for severity, _ in _findings("worker", document))


def _context(**overrides) -> BlueprintContext:
    values = {
        "account_id": "123456789012", "region": "us-east-1", "project_id": "project-one",
        "revision_id": "revision-1", "context_sha256": "a" * 64, "artifact_sha256": "b" * 64,
        "requirements": WorkloadRequirements(region="us-east-1", monthly_budget_minor=8000),
        "required_capabilities": ("cache",), "organization_id": "org", "environment_id": None,
        "connection_id": "3964addb-9f00-4c87-b829-2c3cd3b0b48c",
        "container_image": ContainerImageBinding(DIGEST, 8000, "/healthz"), "plan_run_id": "run-1",
    }
    values.update(overrides)
    return BlueprintContext(**values)


def test_the_web_service_gets_the_cache_endpoint_over_tls():
    compiled = compile_blueprint(BlueprintSelection(blueprint="container-web-service-v1", memory_mb=512, rationale="cache"), _context())
    kinds = {item.resource_type for item in compiled.resources}
    assert "aws_elasticache_serverless_cache" in kinds and "aws_ssm_parameter" not in kinds
    cache = next(item for item in compiled.resources if item.resource_type == "aws_elasticache_serverless_cache")
    assert cache.arguments["engine"] == "valkey" and cache.arguments["snapshot_retention_limit"] == 0
    rendered = json.dumps([item.arguments for item in compiled.resources])
    assert '"REDIS_TLS"' in rendered and '"REDIS_HOST"' in rendered


def _apply_policy(document: dict):
    return build_nova_apply_access_policy(
        document, account_id=ACCOUNT, region="us-east-1",
        blueprint_scope=BlueprintApplyScope(name_suffix=SUFFIX, project_tag=tag(document)),
    )


@pytest.mark.parametrize("variant", VARIANTS)
def test_apply_access_fits_the_sts_limit_and_is_probed(variant):
    policy = _apply_policy(plan(variant))
    encoded = json.dumps(policy.document, sort_keys=True, separators=(",", ":"))
    assert len(encoded) <= 2048 and "elasticache:*" in encoded
    targets = container_simulation_targets(policy.document, role_arn=ROLE)
    assert targets is not None
    probed = {resource for resource, _actions, _context in targets}
    assert f"arn:aws:elasticache:us-east-1:{ACCOUNT}:serverlesscache:{NAME}-cache" in probed
    assert (f"arn:aws:ssm:us-east-1:{ACCOUNT}:parameter/{NAME}-cache-host" in probed) is (variant == "worker")


def test_apply_access_refuses_a_cache_outside_the_tenant():
    document = plan("web")
    change = next(item for item in document["resource_changes"] if item["address"] == CACHE_ADDRESS)
    change["change"]["after"]["name"] = "davdeploy-ffffffffffffffffffff-cache"
    with pytest.raises(NovaApplyAccessPolicyError):
        _apply_policy(document)


def test_a_cache_session_is_not_mistaken_for_a_plain_container():
    policy = deepcopy(_apply_policy(plan("web")).document)
    policy["Statement"][0]["Action"].remove("elasticache:*")
    assert container_simulation_targets(policy, role_arn=ROLE) is None


def test_the_ceiling_creates_only_elasticaches_own_endpoints():
    document = build_nova_apply_container_policy(ROLE)
    endpoint = [item for item in document["Statement"]
                if item.get("Action") == "ec2:CreateVpcEndpoint" and item.get("Resource") == (
                    "arn:aws:ec2:*:*:vpc-endpoint/*")]
    assert endpoint == [{
        "Effect": "Allow", "Action": "ec2:CreateVpcEndpoint", "Resource": "arn:aws:ec2:*:*:vpc-endpoint/*",
        "Condition": {"StringLike": {"ec2:VpceServiceName": "com.amazonaws.elasticache.serverless.*"}},
    }]
    denies = [item for item in document["Statement"]
              if item["Effect"] == "Deny" and item.get("Action") == "ec2:CreateVpcEndpoint"]
    assert len(denies) == 1 and "arn:aws:ec2:*:*:subnet/*" in denies[0]["Resource"]


def _state(variant: str) -> dict:
    """Applied state shaped from the plan: the planned values plus IDs."""
    document = plan(variant)
    module = []
    for item in resources(document):
        values = dict(item["values"])
        if item["type"] in {"aws_vpc", "aws_subnet", "aws_security_group", "aws_internet_gateway",
                            "aws_route_table"}:
            prefix = {"aws_vpc": "vpc", "aws_subnet": "subnet", "aws_security_group": "sg",
                      "aws_internet_gateway": "igw", "aws_route_table": "rtb"}[item["type"]]
            values["id"] = f"{prefix}-{abs(hash(item['address'])) % 16**12:012x}"
            values["tags_all"] = {**(values.get("tags") or {}), "DavDeployManagedBy": "davdeploy"}
        module.append({"mode": item["mode"], "type": item["type"], "address": item["address"], "values": values})
    return {"values": {"root_module": {"resources": module}}}


def test_teardown_records_the_cache_and_its_parameter():
    found = blueprint_resources(_state("worker"), account_id=ACCOUNT, name_suffix=SUFFIX)
    assert found.caches == (f"{NAME}-cache",)
    assert found.parameters == (f"{NAME}-cache-host",)


def test_teardown_refuses_a_foreign_cache():
    state = _state("web")
    cache = next(item for item in state["values"]["root_module"]["resources"]
                 if item["type"] == "aws_elasticache_serverless_cache")
    cache["values"]["name"] = "someone-elses-cache"
    with pytest.raises(NovaTeardownError):
        blueprint_resources(state, account_id=ACCOUNT, name_suffix=SUFFIX)


def test_teardown_reports_a_surviving_cache():
    from botocore.exceptions import ClientError

    class Gone:
        def __getattr__(self, name):
            def call(**_kwargs):
                raise ClientError({"Error": {"Code": "ServerlessCacheNotFoundFault"}}, name)
            return call

    class Present:
        def describe_serverless_caches(self, **_kwargs):
            return {"ServerlessCaches": [{"Status": "deleting"}]}

    class NoParameter:
        def get_parameter(self, **_kwargs):
            raise ClientError({"Error": {"Code": "ParameterNotFound"}}, "GetParameter")

    found = blueprint_resources(_state("worker"), account_id=ACCOUNT, name_suffix=SUFFIX)
    only_cache = type(found)(**{**{key: () for key in found.__dataclass_fields__},
                                "caches": found.caches, "parameters": found.parameters})
    present = verify_blueprint_teardown(
        only_cache, dynamodb=None, s3=None, sqs=None, lambda_client=None, iam=None,
        expected_bucket_owner=ACCOUNT, elasticache=Present(), ssm=NoParameter(),
    )
    assert present["status"] == "TEARDOWN_INCOMPLETE"
    assert present["survivors"] == [{"kind": "cache", "name": f"{NAME}-cache", "code": "STILL_PRESENT"}]
    gone = verify_blueprint_teardown(
        only_cache, dynamodb=None, s3=None, sqs=None, lambda_client=None, iam=None,
        expected_bucket_owner=ACCOUNT, elasticache=Gone(), ssm=NoParameter(),
    )
    assert gone["status"] == "DESTROYED_VERIFIED"


class _CachePriceList:
    """ElastiCache Serverless for Valkey's two us-east-1 rates."""

    RATES: ClassVar[dict[str, tuple[str, str]]] = {"USE1-CachedData:Valkey": ("GB-Hours", "0.0840000000"),
             "USE1-ElastiCacheProcessingUnits:Valkey": ("ElastiCacheProcessingUnit", "0.0000000023")}

    def get_products(self, **kwargs):
        filters = {item["Field"]: item["Value"] for item in kwargs["Filters"]}
        unit, rate = self.RATES[filters["usagetype"]]
        sku = filters["usagetype"].replace(":", "-")
        product = {
            "product": {"sku": sku, "productFamily": "ElastiCache Serverless",
                        "attributes": {**filters}},
            "serviceCode": "AmazonElastiCache", "publicationDate": "2026-11-11T00:00:00Z",
            "terms": {"OnDemand": {"offer": {"sku": sku, "effectiveDate": "2026-11-01T00:00:00Z", "priceDimensions": {
                "d": {"beginRange": "0", "endRange": "Inf", "unit": unit, "pricePerUnit": {"USD": rate}}}}}},
        }
        return {"PriceList": [json.dumps(product)]}


def test_the_cache_is_priced_within_its_usage_limits():
    from davdeploy.generated_plan_pricing import (
        AwsPriceListCatalog,
        TrustedPlanPricingContext,
        _canonical_digest,
        evaluate_generated_plan_pricing,
    )
    from test_generated_plan_pricing import CAPTURED_AT, FakeBatchPriceList

    class PriceList:
        def __init__(self):
            self.container, self.cache = FakeBatchPriceList(), _CachePriceList()

        def get_products(self, **kwargs):
            return (self.cache if kwargs["ServiceCode"] == "AmazonElastiCache" else self.container).get_products(
                **kwargs)

    revision = {
        "target": {"provider": "aws", "region": "us-east-1"},
        "summary": {"selected_profile": "aws-app-runner"},
        "architecture": {"required_capabilities": ["cache"]},
        "application_analysis": {"workload_spec": {"monthly_budget_usd": 300}},
    }
    trusted = TrustedPlanPricingContext.from_persisted_revision(revision, expected_sha256=_canonical_digest(revision))
    evidence = evaluate_generated_plan_pricing(
        plan("web"), trusted_context=trusted, catalog=AwsPriceListCatalog(PriceList(), cache_ttl_seconds=0),
        captured_at=CAPTURED_AT,
    )
    assert evidence.status.value == "COMPLETE", [item.code for item in evidence.findings]
    manifest = evidence.as_manifest_document()
    cache_lines = [line for line in manifest["lines"] if line["address"] == CACHE_ADDRESS]
    assert {line["description"] for line in cache_lines} == {
        "ElastiCache Serverless for Valkey data stored", "ElastiCache Serverless for Valkey processing units"}


@pytest.mark.parametrize("variant", VARIANTS)
def test_the_plan_session_refreshes_only_the_tenants_cache_and_parameter(variant):
    from davdeploy.nova_plan_access import build_nova_plan_access_policy

    policy = build_nova_plan_access_policy(proposal(variant), account_id=ACCOUNT, region="us-east-1")
    encoded = json.dumps(policy.document, separators=(",", ":"))
    assert len(encoded) <= 2048
    assert f"arn:aws:elasticache:us-east-1:{ACCOUNT}:serverlesscache:{NAME}-cache" in encoded
    assert (f"arn:aws:ssm:us-east-1:{ACCOUNT}:parameter/{NAME}-cache-host" in encoded) is (variant == "worker")


def _trusted_and_reported(document: dict, value: GeneratedDeploymentProposal):
    from davdeploy.nova_apply_access import blueprint_apply_access_policy, proposal_blueprint_flags

    flags = proposal_blueprint_flags({item.resource_type for item in value.resources})
    scope = BlueprintApplyScope(name_suffix=SUFFIX, project_tag=tag(document), **flags)
    reported = build_nova_apply_access_policy(document, account_id=ACCOUNT, region="us-east-1", blueprint_scope=scope)
    trusted = blueprint_apply_access_policy(account_id=ACCOUNT, region="us-east-1", scope=scope)
    return reported.document, trusted.document


@pytest.mark.parametrize("variant", VARIANTS)
def test_the_control_plane_recomputes_the_runners_cache_scope(variant):
    reported, trusted = _trusted_and_reported(plan(variant), proposal(variant))
    assert reported == trusted and "elasticache:*" in json.dumps(trusted)


def test_the_control_plane_recomputes_the_runners_worker_scope():
    fixtures = Path(__file__).parent / "fixtures" / "container-worker"
    document = json.loads((fixtures / "plan.json").read_text())
    value = GeneratedDeploymentProposal.model_validate_json((fixtures / "proposal.json").read_text())
    reported, trusted = _trusted_and_reported(document, value)
    assert reported == trusted and "sqs:*" in json.dumps(trusted)


def test_a_teardown_of_a_partly_deleted_deployment_keeps_its_blueprint_scope():
    document = plan("postgres")
    # The service, repository, cluster and cache are gone; only network resources remain to delete.
    network = {"aws_vpc", "aws_subnet", "aws_security_group", "aws_route_table", "aws_internet_gateway"}
    changes = []
    for item in document["resource_changes"]:
        if item["type"] in network:
            before = item["change"]["after"]
            changes.append({**item, "change": {**item["change"], "actions": ["delete"], "before": before,
                                               "after": None}})
    document["resource_changes"] = changes
    reported, trusted = _trusted_and_reported(document, proposal("postgres"))
    assert reported == trusted and "rds:*" in json.dumps(trusted)


@pytest.mark.parametrize("variant", VARIANTS)
def test_no_probed_action_falls_under_the_inline_ceilings_service_deny(variant):
    from fnmatch import fnmatchcase

    from davdeploy.nova_apply_access import build_nova_apply_role_policy

    inline = build_nova_apply_role_policy(ROLE)
    service_deny = next(item for item in inline["Statement"]
                        if item["Effect"] == "Deny" and "NotAction" in item and item.get("Resource") == "*")
    targets = container_simulation_targets(_apply_policy(plan(variant)).document, role_arn=ROLE)
    assert targets is not None
    denied = sorted({action for _resource, actions, _context in targets for action in actions
                     if not any(fnmatchcase(action, pattern) for pattern in service_deny["NotAction"])})
    assert denied == []
