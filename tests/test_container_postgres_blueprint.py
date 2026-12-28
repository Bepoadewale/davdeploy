"""The container + PostgreSQL blueprint (container-postgres-v1).

The plan fixture is a real ``terraform show -json`` of the compiled blueprint
(AWS provider 6.75.0), so policy, pricing and apply access are checked against
what Terraform actually plans.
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
from davdeploy.generated_plan_container_policy import (
    DEFAULT_CONTAINER_RDS_USAGE,
    SERVICE_ADDRESS,
    check_container_blueprint,
    container_unknown_paths,
)
from davdeploy.nova_apply_access import (
    BlueprintApplyScope,
    NovaApplyAccessPolicyError,
    build_nova_apply_access_policy,
    container_simulation_targets,
    rds_service_linked_role_arn,
)
from davdeploy.nova_blueprint_selection import required_blueprint
from davdeploy.nova_blueprints import BlueprintContext, BlueprintSelection, compile_blueprint
from davdeploy.nova_container_blueprint import ContainerImageBinding
from davdeploy.nova_container_image_push import container_image_push_block

FIXTURES = Path(__file__).parent / "fixtures" / "container-postgres"
ACCOUNT = "654654474502"
SUFFIX = "c17534630b5dfcafebe9"
DIGEST = "sha256:5109d629cc3514d8f76c678344bc5b5c77b18a32cb5be7bb73ed2f15a456a60b"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-3964addb-9f00-4c87-b829-2c3cd3b0b48c"
SELECTION = BlueprintSelection(
    blueprint="container-postgres-v1", memory_mb=512, rationale="A web app with a database."
)


def plan() -> dict:
    return json.loads((FIXTURES / "plan.json").read_text())


def proposal() -> GeneratedDeploymentProposal:
    return GeneratedDeploymentProposal.model_validate_json((FIXTURES / "proposal.json").read_text())


def resources(document: dict) -> tuple[dict, ...]:
    return tuple(document["planned_values"]["root_module"]["resources"])


def tag(document: dict) -> str:
    vpc = next(item for item in resources(document) if item["address"] == "aws_vpc.service_vpc")
    return vpc["values"]["tags"]["DavDeployProject"]


def context(**overrides) -> BlueprintContext:
    values = {
        "account_id": "123456789012",
        "region": "us-east-1",
        "project_id": "project-one",
        "revision_id": "revision-1",
        "context_sha256": "a" * 64,
        "artifact_sha256": "b" * 64,
        "requirements": WorkloadRequirements(region="us-east-1", monthly_budget_minor=8000),
        "required_capabilities": ("relational_data",),
        "organization_id": "org",
        "environment_id": None,
        "connection_id": "3964addb-9f00-4c87-b829-2c3cd3b0b48c",
        "container_image": ContainerImageBinding(DIGEST, 8000, "/healthz"),
        "plan_run_id": "run-1",
    }
    values.update(overrides)
    return BlueprintContext(**values)


def _by_type(value: GeneratedDeploymentProposal) -> dict[str, list]:
    found: dict[str, list] = {}
    for item in value.resources:
        found.setdefault(item.resource_type, []).append(item)
    return found


def test_a_container_image_with_relational_data_selects_the_postgres_blueprint():
    image = ContainerImageBinding(DIGEST, 8000, "/healthz")
    assert required_blueprint(context(container_image=image)) == "container-postgres-v1"
    assert (
        required_blueprint(context(container_image=image, required_capabilities=()))
        == "container-web-service-v1"
    )


def test_the_blueprint_adds_a_private_database_the_service_reaches_by_reference():
    compiled = compile_blueprint(SELECTION, context())
    kinds = _by_type(compiled)

    cluster = kinds["aws_rds_cluster"][0].arguments
    # Aurora refuses the Multi-AZ-only publicly_accessible flag; the writer instance is private.
    assert cluster["manage_master_user_password"] is True and "publicly_accessible" not in cluster
    assert kinds["aws_rds_cluster_instance"][0].arguments["publicly_accessible"] is False
    assert cluster["deletion_protection"] is True and cluster["skip_final_snapshot"] is False
    assert cluster["final_snapshot_identifier"].startswith(
        f"{cluster['cluster_identifier'].rsplit('-', 1)[0]}-final-"
    )
    container = kinds["aws_ecs_express_gateway_service"][0].arguments["primary_container"][0]
    assert [item["name"] for item in container["environment"]] == [
        "DATABASE_HOST",
        "DATABASE_PORT",
        "DATABASE_NAME",
        "DATABASE_USER",
    ]
    secret = container["secret"][0]
    assert secret["name"] == "DATABASE_SECRET"
    assert secret["value_from"]["value_type"] == "secret_reference"
    assert len(kinds["aws_subnet"]) == 4


def test_each_plan_run_names_its_own_final_snapshot():
    first = _by_type(compile_blueprint(SELECTION, context(plan_run_id="run-1")))["aws_rds_cluster"][
        0
    ]
    second = _by_type(compile_blueprint(SELECTION, context(plan_run_id="run-2")))[
        "aws_rds_cluster"
    ][0]
    assert (
        first.arguments["final_snapshot_identifier"]
        != second.arguments["final_snapshot_identifier"]
    )


def test_the_postgres_blueprint_needs_relational_data():
    with pytest.raises(ValueError):
        compile_blueprint(SELECTION, context(required_capabilities=()))


def test_a_plain_secret_value_on_the_service_is_still_refused():
    raw = json.loads(proposal().model_dump_json())
    service = next(
        item
        for item in raw["resources"]
        if item["resource_type"] == "aws_ecs_express_gateway_service"
    )
    service["arguments"]["primary_container"][0]["secret"][0]["value_from"] = (
        "arn:aws:secretsmanager:x"
    )
    with pytest.raises(ValueError):
        GeneratedDeploymentProposal.model_validate(raw)


def _configuration(value: GeneratedDeploymentProposal) -> dict:
    block = container_image_push_block(value)
    assert block is not None
    return {"resource": {"terraform_data": {"container_image_push": block[0]}}}


def _findings(document: dict) -> set[tuple[str, str]]:
    value = proposal()
    findings, _ = check_container_blueprint(
        document,
        resources(document),
        account_id=ACCOUNT,
        region="us-east-1",
        proposal=value,
        trusted_configuration=_configuration(value),
    )
    return {(severity, code) for severity, code, *_ in findings}


def test_policy_leaves_only_reviews_for_the_real_plan():
    assert {severity for severity, _code in _findings(plan())} == {"review"}


def test_only_the_database_endpoint_and_secret_may_be_unknown_in_the_container():
    allowed = container_unknown_paths(SERVICE_ADDRESS, plan())
    assert ("primary_container", 0, "environment", 0, "value") in allowed
    assert ("primary_container", 0, "secret", 0, "value_from") in allowed

    document = plan()
    service = next(
        item
        for item in document["configuration"]["root_module"]["resources"]
        if item["address"] == SERVICE_ADDRESS
    )
    service["expressions"]["primary_container"][0]["secret"][0]["value_from"]["references"] = [
        "aws_secretsmanager_secret.other.arn",
        "aws_secretsmanager_secret.other",
    ]
    assert ("primary_container", 0, "secret", 0, "value_from") not in container_unknown_paths(
        SERVICE_ADDRESS, document
    )


def _set(document: dict, address: str, **values) -> dict:
    for item in resources(document):
        if item["address"] == address:
            item["values"].update(values)
    return document


@pytest.mark.parametrize(
    "address,values,code",
    [
        ("aws_rds_cluster.records", {"publicly_accessible": True}, "container_database_invalid"),
        ("aws_rds_cluster.records", {"enable_http_endpoint": True}, "container_database_invalid"),
        (
            "aws_rds_cluster.records",
            {"final_snapshot_identifier": "other"},
            "container_database_invalid",
        ),
        (
            "aws_subnet.database_subnet_a",
            {"map_public_ip_on_launch": True},
            "container_database_subnet_invalid",
        ),
        (
            "aws_security_group.database_security",
            {
                "ingress": [
                    {
                        "cidr_blocks": ["0.0.0.0/0"],
                        "description": "PostgreSQL from the service VPC",
                        "from_port": 5432,
                        "ipv6_cidr_blocks": [],
                        "prefix_list_ids": [],
                        "protocol": "tcp",
                        "security_groups": [],
                        "self": False,
                        "to_port": 5432,
                    }
                ]
            },
            "container_database_security_invalid",
        ),
    ],
)
def test_policy_denies_a_database_that_is_not_private(address, values, code):
    assert ("deny", code) in _findings(_set(plan(), address, **values))


def test_policy_denies_extra_environment_on_the_container():
    document = plan()
    for item in resources(document):
        if item["address"] == SERVICE_ADDRESS:
            item["values"]["primary_container"][0]["environment"].append(
                {"name": "EXTRA", "value": "x"}
            )
    assert ("deny", "container_definition_invalid") in _findings(document)


def test_a_container_without_its_database_keeps_the_plain_inventory():
    document = plan()
    document["planned_values"]["root_module"]["resources"] = [
        item
        for item in resources(document)
        if item["address"] != "aws_rds_cluster_instance.database_writer"
    ]
    assert ("deny", "container_inventory_unsupported") in _findings(document)


def _revision(**workload) -> dict:
    return {
        "target": {"provider": "aws", "region": "us-east-1"},
        "summary": {"selected_profile": "aws-ecs-fargate"},
        "architecture": {"required_capabilities": ["relational_data"]},
        "application_analysis": {"workload_spec": {"monthly_budget_usd": 300, **workload}},
    }


def _context_for(revision: dict):
    from davdeploy.generated_plan_pricing import TrustedPlanPricingContext, _canonical_digest

    return TrustedPlanPricingContext.from_persisted_revision(
        revision, expected_sha256=_canonical_digest(revision)
    )


def test_an_unsized_container_database_revision_gets_davdeploy_aurora_bounds():
    priced = _context_for(_revision())
    assert priced.rds_usage_assumptions is not None
    assert (
        priced.rds_usage_assumptions["aurora_monthly_storage_gb_month"]
        == (DEFAULT_CONTAINER_RDS_USAGE["aurora_monthly_storage_gb_month"])
    )
    plain = _revision()
    plain["architecture"]["required_capabilities"] = []
    assert _context_for(plain).rds_usage_assumptions is None


def test_the_default_bounds_price_the_planned_service_and_database_completely():
    from davdeploy.generated_plan_pricing import (
        AwsPriceListCatalog,
        evaluate_generated_plan_pricing,
    )
    from test_generated_plan_pricing import CAPTURED_AT, FakeBatchPriceList, FakeRdsPriceList

    class PriceList:
        """The container prices from the batch fake; Aurora and its secret from the RDS fake."""

        def __init__(self):
            self.container, self.database = FakeBatchPriceList(), FakeRdsPriceList()

        def get_products(self, **kwargs):
            database = kwargs["ServiceCode"] in {"AmazonRDS", "AWSSecretsManager"}
            return (self.database if database else self.container).get_products(**kwargs)

    evidence = evaluate_generated_plan_pricing(
        plan(),
        trusted_context=_context_for(_revision()),
        catalog=AwsPriceListCatalog(PriceList(), cache_ttl_seconds=0),
        captured_at=CAPTURED_AT,
    )
    assert evidence.status.value == "COMPLETE", [item.code for item in evidence.findings]
    from datetime import timedelta

    from davdeploy.generated_plan_pricing import pricing_evidence_is_approval_eligible

    assert pricing_evidence_is_approval_eligible(
        evidence.as_manifest_document(),
        trusted_context=_context_for(_revision()),
        now=CAPTURED_AT + timedelta(minutes=1),
    )


def _apply_policy(document: dict):
    return build_nova_apply_access_policy(
        document,
        account_id=ACCOUNT,
        region="us-east-1",
        blueprint_scope=BlueprintApplyScope(name_suffix=SUFFIX, project_tag=tag(document)),
    )


def test_apply_access_adds_only_the_tenants_database_within_the_sts_limit():
    policy = _apply_policy(plan())
    encoded = json.dumps(policy.document, sort_keys=True, separators=(",", ":"))
    assert len(encoded) <= 2048
    assert f"arn:aws:*:us-east-1:{ACCOUNT}:*davdeploy-{SUFFIX}*" in encoded and "rds:*" in encoded
    assert "lambda:" not in encoded and "dynamodb:" not in encoded


def test_apply_access_probes_cover_the_database_and_its_service_linked_role():
    targets = container_simulation_targets(_apply_policy(plan()).document, role_arn=ROLE)
    assert targets is not None
    probed = {resource for resource, _actions, _context in targets}
    assert f"arn:aws:rds:us-east-1:{ACCOUNT}:cluster:davdeploy-{SUFFIX}-probe" in probed
    assert rds_service_linked_role_arn(ACCOUNT) in probed


def test_a_container_session_is_not_mistaken_for_one_with_a_database():
    policy = deepcopy(_apply_policy(plan()).document)
    policy["Statement"][0]["Action"].remove("rds:*")
    assert container_simulation_targets(policy, role_arn=ROLE) is None


def test_apply_access_refuses_a_database_cluster_outside_the_tenant():
    document = plan()
    change = next(
        item
        for item in document["resource_changes"]
        if item["address"] == "aws_rds_cluster.records"
    )
    change["change"]["after"]["cluster_identifier"] = "davdeploy-ffffffffffffffffffff-database"
    with pytest.raises(NovaApplyAccessPolicyError, match="outside its tenant prefix"):
        _apply_policy(document)


def test_the_ceiling_authorizes_security_group_rules_only_on_tagged_groups():
    from davdeploy.nova_apply_access import build_nova_apply_container_policy

    statements = build_nova_apply_container_policy(ROLE)["Statement"]
    allowed = {
        action for item in statements if item["Effect"] == "Allow" for action in item["Action"]
    }
    assert {"ec2:AuthorizeSecurityGroupIngress", "ec2:AuthorizeSecurityGroupEgress"} <= allowed
    deny = next(
        item
        for item in statements
        if item["Effect"] == "Deny" and "ec2:AuthorizeSecurityGroupIngress" in item["Action"]
    )
    assert "arn:aws:ec2:*:*:security-group/*" in deny["Resource"]
    assert deny["Condition"] == {"Null": {"aws:ResourceTag/DavDeployProject": "true"}}
    targets = container_simulation_targets(_apply_policy(plan()).document, role_arn=ROLE)
    assert any(
        "ec2:AuthorizeSecurityGroupIngress" in actions for _resource, actions, _context in targets
    )


def test_a_new_aurora_clusters_computed_public_flag_is_allowed_only_with_private_instances():
    from davdeploy.generated_plan_policy import _allowed_policy_unknown_paths

    document = plan()
    change = next(
        item
        for item in document["resource_changes"]
        if item["address"] == "aws_rds_cluster.records"
    )
    assert change["change"]["after_unknown"].get("publicly_accessible") is True
    allowed = _allowed_policy_unknown_paths(
        "aws_rds_cluster", "aws_rds_cluster.records", change["change"], proposal(), document, None
    )
    assert ("publicly_accessible",) in allowed
    _set(document, "aws_rds_cluster_instance.database_writer", publicly_accessible=True)
    assert ("publicly_accessible",) not in _allowed_policy_unknown_paths(
        "aws_rds_cluster", "aws_rds_cluster.records", change["change"], proposal(), document, None
    )


def _update_findings(document: dict) -> set[tuple[str, str]]:
    value = GeneratedDeploymentProposal.model_validate_json((FIXTURES / "update-proposal.json").read_text())
    findings, _ = check_container_blueprint(
        document,
        resources(document),
        account_id=ACCOUNT,
        region="us-east-1",
        proposal=value,
        trusted_configuration=_configuration(value),
    )
    return {(severity, code) for severity, code, *_ in findings}


def test_an_update_of_a_deployed_service_keeps_its_known_database_settings():
    document = json.loads((FIXTURES / "update-plan.json").read_text())
    assert {severity for severity, _code in _update_findings(document)} == {"review"}


@pytest.mark.parametrize(
    "field,value",
    [
        ("environment", "elsewhere.example.com"),
        ("secret", "arn:aws:secretsmanager:us-east-1:654654474502:secret:rds!cluster-other-AAAAAA"),
    ],
)
def test_an_update_refuses_database_settings_that_are_not_the_plans_own(field, value):
    document = json.loads((FIXTURES / "update-plan.json").read_text())
    service = next(item for item in resources(document) if item["address"] == SERVICE_ADDRESS)
    item = service["values"]["primary_container"][0][field][0]
    item["value" if field == "environment" else "value_from"] = value
    assert ("deny", "container_definition_invalid") in _update_findings(document)
