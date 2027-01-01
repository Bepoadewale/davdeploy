"""The container blueprints' user sign-in add-on: a Cognito user pool and its app client.

The plan fixtures are real ``terraform show -json`` output (AWS provider 6.75.0) of the
web service with sign-in, and of the PostgreSQL service with sign-in and a cache.
"""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import replace
from fnmatch import fnmatchcase
from pathlib import Path

import pytest
from botocore.exceptions import ClientError
from davdeploy.blueprint_capabilities import profile_capability_gap
from davdeploy.generated_deployment_contract import (
    GeneratedDeploymentProposal,
    GeneratedResource,
    WorkloadRequirements,
)
from davdeploy.generated_plan_container_policy import (
    CLIENT_ADDRESS,
    POOL_ADDRESS,
    check_container_blueprint,
)
from davdeploy.generated_plan_pricing import _conditional_zero_charge_error
from davdeploy.nova_apply_access import (
    BlueprintApplyScope,
    NovaApplyAccessPolicyError,
    blueprint_apply_access_policy,
    build_nova_apply_access_policy,
    build_nova_apply_container_policy,
    build_nova_apply_identity_policy,
    build_nova_apply_role_policy,
    container_simulation_targets,
    proposal_blueprint_flags,
)
from davdeploy.nova_blueprints import BlueprintContext, BlueprintSelection, compile_blueprint
from davdeploy.nova_container_blueprint import ContainerImageBinding, container_resources
from davdeploy.nova_container_image_push import container_image_push_block
from davdeploy.nova_plan_access import build_nova_plan_access_policy
from davdeploy.nova_teardown import (
    NovaTeardownError,
    blueprint_resources,
    verify_blueprint_teardown,
)

FIXTURES = Path(__file__).parent / "fixtures" / "container-identity"
ACCOUNT = "654654474502"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-3964addb-9f00-4c87-b829-2c3cd3b0b48c"
DIGEST = "sha256:5109d629cc3514d8f76c678344bc5b5c77b18a32cb5be7bb73ed2f15a456a60b"
VARIANTS = ("web", "postgres")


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


def name(document: dict) -> str:
    return planned(document, "aws_ecs_express_gateway_service.service")["service_name"]


def suffix(document: dict) -> str:
    return name(document).removeprefix("davdeploy-")


def _findings(variant: str, document: dict) -> set[tuple[str, str]]:
    value = proposal(variant)
    block = container_image_push_block(value)
    assert block is not None
    findings, _ = check_container_blueprint(
        document, resources(document), account_id=ACCOUNT, region="us-east-1", proposal=value,
        trusted_configuration={"resource": {"terraform_data": {"container_image_push": block[0]}}},
    )
    return {(severity, code) for severity, code, *_ in findings}


# The blueprint and the planner.

def _context(*capabilities: str) -> BlueprintContext:
    return BlueprintContext(
        account_id="123456789012", region="us-east-1", project_id="project-one", revision_id="revision-1",
        context_sha256="a" * 64, artifact_sha256="b" * 64,
        requirements=WorkloadRequirements(region="us-east-1", monthly_budget_minor=8000),
        required_capabilities=capabilities, organization_id="org", environment_id=None,
        connection_id="3964addb-9f00-4c87-b829-2c3cd3b0b48c",
        container_image=ContainerImageBinding(DIGEST, 8000, "/healthz"), plan_run_id="run-1",
    )


def test_the_planner_offers_sign_in_with_the_database_cache_storage_and_jobs():
    assert profile_capability_gap("aws-app-runner", {"identity"}) is None
    assert profile_capability_gap("aws-app-runner", {"identity", "cache"}) is None
    assert profile_capability_gap("aws-ecs-fargate", {"identity", "relational_data", "cache"}) is None
    assert profile_capability_gap("aws-ecs-fargate", {
        "identity", "relational_data", "cache", "file_storage", "jobs",
    }) is None
    assert profile_capability_gap("aws-app-runner", {"identity", "jobs"})
    assert "user sign-in" in profile_capability_gap("aws-lambda-api", {"identity", "file_storage", "jobs",
                                                                       "nosql_data"})


def test_the_service_gets_the_pool_and_its_public_client():
    compiled = compile_blueprint(
        BlueprintSelection(blueprint="container-web-service-v1", memory_mb=512, rationale="sign-in"),
        _context("identity"))
    by_type = {item.resource_type: item for item in compiled.resources}
    pool, client = by_type["aws_cognito_user_pool"], by_type["aws_cognito_user_pool_client"]
    assert pool.arguments["user_pool_tier"] == "LITE" and pool.arguments["username_attributes"] == ["email"]
    assert client.arguments["generate_secret"] is False
    service = by_type["aws_ecs_express_gateway_service"].arguments["primary_container"][0]
    assert [item["name"] for item in service["environment"]] == [
        "COGNITO_USER_POOL_ID", "COGNITO_CLIENT_ID", "COGNITO_REGION"]
    assert any("COGNITO_USER_POOL_ID" in line for line in compiled.limitations)


def test_postgres_container_composes_sign_in_private_uploads_and_background_jobs():
    image = ContainerImageBinding(DIGEST, 8000, "/healthz", ("python", "worker.py"))
    context = replace(_context("identity", "relational_data", "cache", "file_storage", "jobs"),
                      container_image=image)
    compiled = compile_blueprint(
        BlueprintSelection(blueprint="container-postgres-v1", memory_mb=512, rationale="composed app"),
        context,
    )
    by_id = {item.resource_id: item for item in compiled.resources}
    assert {"uploads", "uploads-owner", "uploads-public-access", "uploads-encryption", "uploads-policy"} <= set(by_id)
    assert {"jobs", "worker", "database-host", "database-secret-arn", "task-db-secret-access"} <= set(by_id)
    assert by_id["task-upload-access"].resource_type == "aws_iam_role_policy"
    assert by_id["uploads"].arguments["force_destroy"] is True
    worker_db_grant = json.loads(by_id["task-db-secret-access"].arguments["policy"])["Statement"][0]
    assert worker_db_grant["Resource"] == "arn:aws:secretsmanager:us-east-1:123456789012:secret:rds!cluster-*"
    assert worker_db_grant["Condition"]["StringEquals"]["aws:ResourceTag/aws:rds:primaryDBClusterArn"] == (
        f"arn:aws:rds:us-east-1:123456789012:cluster:{by_id['records'].arguments['cluster_identifier']}"
    )
    bucket_policy = json.loads(by_id["uploads-policy"].arguments["policy"])
    assert bucket_policy["Statement"][0]["Condition"] == {
        "Bool": {"aws:SecureTransport": "false", "aws:PrincipalIsAWSService": "false"}}


def test_sign_in_with_a_worker_is_supported_with_database_and_cache():
    image = ContainerImageBinding(DIGEST, 8000, "/healthz", worker_command=("python", "worker.py"))
    resources = container_resources(
        account_id=ACCOUNT, region="us-east-1", connection_id="3964addb-9f00-4c87-b829-2c3cd3b0b48c",
        name="davdeploy-" + "a" * 20, image=image, cpu=256, memory_mb=512,
        final_snapshot="davdeploy-final", worker_boundary="arn:aws:iam::654654474502:policy/b",
        worker_enabled=True, cache=True, identity=True,
    )
    assert {item["resource_id"] for item in resources} >= {"worker", "users", "cache", "records"}


def test_composed_customer_container_plan_session_policy_fits_sts_limit():
    image = ContainerImageBinding(
        DIGEST,
        8000,
        "/healthz",
        worker_command=("python", "worker.py"),
        runtime_capabilities=("polly-synthesize-speech",),
    )
    resources = container_resources(
        account_id=ACCOUNT,
        region="us-east-1",
        connection_id="3964addb-9f00-4c87-b829-2c3cd3b0b48c",
        name="davdeploy-" + "a" * 20,
        image=image,
        cpu=256,
        memory_mb=512,
        final_snapshot="davdeploy-final",
        worker_boundary=f"arn:aws:iam::{ACCOUNT}:policy/davdeployWorkerBoundary",
        worker_enabled=True,
        cache=True,
        identity=True,
        file_storage=True,
    )
    candidate = GeneratedDeploymentProposal(
        contract_version="1.1",
        source_revision="revision-1",
        context_digest="a" * 64,
        resources=tuple(GeneratedResource.model_validate(item) for item in resources),
        requirements=WorkloadRequirements(region="us-east-1"),
    )

    policy = build_nova_plan_access_policy(
        candidate, account_id=ACCOUNT, region="us-east-1"
    ).document
    encoded = json.dumps(policy, sort_keys=True, separators=(",", ":"))

    assert len(encoded.encode()) <= 2048
    action_deny = next(
        item for item in policy["Statement"]
        if item["Effect"] == "Deny" and item.get("Resource") == "*" and "NotAction" in item
    )
    assert not any(
        fnmatchcase(action, pattern)
        for action in (
            "ecs:UpdateService",
            "rds:ModifyDBCluster",
            "sqs:ReceiveMessage",
            "s3:GetObject",
            "secretsmanager:GetSecretValue",
            "lambda:InvokeFunction",
        )
        for pattern in action_deny["NotAction"]
    )
    scope_deny = next(
        item for item in policy["Statement"] if item["Effect"] == "Deny" and "NotResource" in item
    )
    assert "ecs:DescribeTaskDefinition" in scope_deny["NotAction"]
    assert "ecs:DescribeTasks" not in scope_deny["NotAction"]


def test_the_planner_is_told_the_add_ons_are_part_of_the_offer():
    from davdeploy.nova_blueprint_selection import _add_on_note

    note = _add_on_note(_context("identity", "cache"))
    assert "Cognito user pool" in note and "Valkey" in note and "not reasons to choose unsupported" in note
    assert _add_on_note(_context()) == ""


# Plan policy.

@pytest.mark.parametrize("variant", VARIANTS)
def test_policy_leaves_only_reviews_for_each_real_sign_in_plan(variant):
    assert {severity for severity, _ in _findings(variant, plan(variant))} == {"review"}


@pytest.mark.parametrize("field,value", [
    ("lambda_config", [{"pre_sign_up": "arn:aws:lambda:us-east-1:654654474502:function:other"}]),
    ("deletion_protection", "ACTIVE"),
    ("user_pool_tier", "PLUS"),
    ("email_configuration", [{"configuration_set": None, "email_sending_account": "DEVELOPER",
                              "from_email_address": None, "reply_to_email_address": None,
                              "source_arn": "arn:aws:ses:us-east-1:654654474502:identity/example.com"}]),
    ("name", "someone-elses-users"),
])
def test_policy_denies_a_pool_outside_the_blueprints_settings(field, value):
    document = plan("web")
    planned(document, POOL_ADDRESS)[field] = value
    assert ("deny", "container_identity_pool_invalid") in _findings("web", document)


@pytest.mark.parametrize("field,value", [
    ("generate_secret", True),
    ("callback_urls", ["https://attacker.example.com"]),
    ("allowed_oauth_flows", ["implicit"]),
    ("explicit_auth_flows", ["ALLOW_ADMIN_USER_PASSWORD_AUTH"]),
])
def test_policy_denies_a_client_with_a_secret_oauth_or_other_flows(field, value):
    document = plan("web")
    planned(document, CLIENT_ADDRESS)[field] = value
    assert ("deny", "container_identity_client_invalid") in _findings("web", document)


def test_policy_denies_a_service_given_another_pool():
    document = plan("web")
    service = next(item for item in document["configuration"]["root_module"]["resources"]
                   if item["address"] == "aws_ecs_express_gateway_service.service")
    environment = service["expressions"]["primary_container"][0]["environment"]
    environment[0]["value"] = {"constant_value": "us-east-1_Someone"}
    planned(document, "aws_ecs_express_gateway_service.service")["primary_container"][0]["environment"][0][
        "value"] = "us-east-1_Someone"
    assert any(severity == "deny" for severity, _ in _findings("web", document))


def test_a_replan_accepts_the_pool_as_aws_reports_it_back():
    document = plan("web")
    pool = planned(document, POOL_ADDRESS)
    pool["alias_attributes"] = []
    pool["id"] = "us-east-1_AbCdEf123"
    client = planned(document, CLIENT_ADDRESS)
    client["user_pool_id"] = "us-east-1_AbCdEf123"
    assert {severity for severity, _ in _findings("web", document)} == {"review"}


# Pricing.

def test_the_lite_pool_and_its_client_have_no_direct_charge():
    document = plan("web")
    assert _conditional_zero_charge_error("aws_cognito_user_pool", planned(document, POOL_ADDRESS),
                                          POOL_ADDRESS, document) is None
    for field, value in (("user_pool_tier", "ESSENTIALS"), ("user_pool_add_ons", [{"advanced_security_mode": "ENFORCED"}]),
                         ("sms_configuration", [{"external_id": "x", "sns_caller_arn": "arn"}])):
        values = {**planned(document, POOL_ADDRESS), field: value}
        assert _conditional_zero_charge_error("aws_cognito_user_pool", values, POOL_ADDRESS, document)[0] == (
            "cognito_pricing_unavailable")


# The deploy session.

def _apply_policy(document: dict):
    return build_nova_apply_access_policy(
        document, account_id=ACCOUNT, region="us-east-1",
        blueprint_scope=BlueprintApplyScope(name_suffix=suffix(document), project_tag=tag(document)),
    )


@pytest.mark.parametrize("variant", VARIANTS)
def test_apply_access_pins_the_pool_to_its_tag_within_the_sts_limit(variant):
    document = plan(variant)
    policy = _apply_policy(document).document
    encoded = json.dumps(policy, sort_keys=True, separators=(",", ":"))
    assert len(encoded) <= 2048
    pool_statements = [item for item in policy["Statement"] if "cognito-idp" in json.dumps(item.get("Action"))]
    assert {"Effect": "Allow", "Action": "cognito-idp:CreateUserPool", "Resource": "*",
            "Condition": {"StringEquals": {"aws:RequestTag/DavDeployProject": tag(document)}}} in pool_statements
    assert {"Effect": "Allow", "Action": "cognito-idp:*",
            "Resource": f"arn:aws:cognito-idp:us-east-1:{ACCOUNT}:userpool/*",
            "Condition": {"StringEquals": {"aws:ResourceTag/DavDeployProject": tag(document)}}} in pool_statements


@pytest.mark.parametrize("variant", VARIANTS)
def test_the_control_plane_recomputes_the_runners_sign_in_scope(variant):
    document, value = plan(variant), proposal(variant)
    flags = proposal_blueprint_flags({item.resource_type for item in value.resources})
    assert flags["container_identity"] is True
    scope = BlueprintApplyScope(name_suffix=suffix(document), project_tag=tag(document), **flags)
    reported = build_nova_apply_access_policy(document, account_id=ACCOUNT, region="us-east-1",
                                              blueprint_scope=scope)
    assert reported.document == blueprint_apply_access_policy(account_id=ACCOUNT, region="us-east-1",
                                                              scope=scope).document


def test_apply_access_refuses_a_pool_outside_the_tenant():
    document = plan("web")
    change = next(item for item in document["resource_changes"] if item["address"] == POOL_ADDRESS)
    change["change"]["after"]["tags"]["DavDeployProject"] = "sha256:" + "f" * 64
    with pytest.raises(NovaApplyAccessPolicyError):
        _apply_policy(document)
    document = plan("web")
    change = next(item for item in document["resource_changes"] if item["address"] == CLIENT_ADDRESS)
    change["change"]["after"]["name"] = "davdeploy-ffffffffffffffffffff-web"
    with pytest.raises(NovaApplyAccessPolicyError):
        _apply_policy(document)


def test_a_scope_can_compose_sign_in_database_cache_and_a_worker():
    scope = BlueprintApplyScope(name_suffix="a" * 20, project_tag="sha256:" + "b" * 64, container=True,
                                container_database=True, container_cache=True, container_worker=True,
                                container_identity=True)
    assert scope.container_worker and scope.container_identity


def test_a_scope_rejects_missing_container_add_on_dependencies():
    common = {"name_suffix": "a" * 20, "project_tag": "sha256:" + "b" * 64, "container": True}
    for add_ons in (
        {"container_file_storage": True},
        {"container_identity": True, "container_file_storage": True},
        {"container_identity": True, "container_worker": True},
    ):
        with pytest.raises(NovaApplyAccessPolicyError):
            BlueprintApplyScope(**common, **add_ons)


@pytest.mark.parametrize("variant", VARIANTS)
def test_the_sign_in_session_is_probed_at_its_pool(variant):
    document = plan(variant)
    targets = container_simulation_targets(_apply_policy(document).document, role_arn=ROLE)
    assert targets is not None
    by_resource = {(resource, frozenset(context.items())): actions for resource, actions, context in targets}
    pool_probes = [actions for (resource, _), actions in by_resource.items() if ":userpool/" in resource]
    assert pool_probes and "cognito-idp:DeleteUserPool" in pool_probes[0]
    assert any("cognito-idp:CreateUserPool" in actions for (resource, _), actions in by_resource.items()
               if resource == "*")


def test_a_sign_in_session_is_not_mistaken_for_a_plain_container():
    policy = deepcopy(_apply_policy(plan("web")).document)
    policy["Statement"] = [item for item in policy["Statement"] if "cognito-idp:*" != item.get("Action")]
    assert container_simulation_targets(policy, role_arn=ROLE) is None


# The deploy role's ceiling.

def test_the_identity_policy_binds_pools_to_a_tenant_tag():
    document = build_nova_apply_identity_policy(ROLE)
    create, listing, change, _read = document["Statement"]
    assert create == {"Effect": "Allow", "Action": "cognito-idp:CreateUserPool", "Resource": "*",
                      "Condition": {"Null": {"aws:RequestTag/DavDeployProject": "false"}}}
    assert listing == {"Effect": "Allow", "Action": "cognito-idp:ListUserPools", "Resource": "*"}
    assert change["Resource"] == f"arn:aws:cognito-idp:*:{ACCOUNT}:userpool/*"
    assert change["Condition"] == {"Null": {"aws:ResourceTag/DavDeployProject": "false"}}
    assert not any(action.startswith("cognito-idp:Admin") for action in change["Action"])
    assert len(json.dumps(document, separators=(",", ":"))) <= 6144
    assert "cognito" not in json.dumps(build_nova_apply_container_policy(ROLE))


def test_the_inline_ceiling_leaves_cognito_to_the_identity_policy():
    inline = build_nova_apply_role_policy(ROLE)
    assert len(json.dumps(inline, separators=(",", ":"))) <= 10240
    deny = next(item for item in inline["Statement"] if item["Effect"] == "Deny" and "NotAction" in item
                and "cloudwatch:*" in item["NotAction"])
    assert "cognito-idp:*" in deny["NotAction"]


def test_the_template_is_rendered_from_the_policy_builders():
    import subprocess
    import sys

    rendered = subprocess.run([sys.executable, "scripts/render_customer_nova_apply_role.py"], check=True,
                              capture_output=True, text=True).stdout
    template = Path("infrastructure/cloudformation/customer-nova-apply-role.yaml").read_text()
    assert rendered == template and "davdeployNovaApplyIdentity-" in template


# The plan session.

@pytest.mark.parametrize("variant", VARIANTS)
def test_the_plan_session_reads_only_davdeploys_pools(variant):
    policy = build_nova_plan_access_policy(proposal(variant), account_id=ACCOUNT, region="us-east-1").document
    assert len(json.dumps(policy, separators=(",", ":"))) <= 2048
    assert {"Effect": "Deny", "Action": "cognito-idp:*", "Resource": "*", "Condition": {
        "StringNotEquals": {"aws:ResourceTag/DavDeployManagedBy": "davdeploy"}}} in policy["Statement"]
    action_deny = next(item for item in policy["Statement"] if item["Effect"] == "Deny"
                       and item.get("Resource") == "*" and "NotAction" in item)
    cognito = {action for action in action_deny["NotAction"] if action.startswith("cognito-idp:")}
    assert cognito == {"cognito-idp:DescribeUserPool", "cognito-idp:DescribeUserPoolClient",
                       "cognito-idp:GetUserPoolMfaConfig"}


# Teardown.

def _state(variant: str, pool_id: str = "us-east-1_AbCdEf123") -> dict:
    module = []
    for item in resources(plan(variant)):
        values = dict(item["values"])
        if item["type"] in {"aws_vpc", "aws_subnet", "aws_security_group", "aws_internet_gateway", "aws_route_table"}:
            prefix = {"aws_vpc": "vpc", "aws_subnet": "subnet", "aws_security_group": "sg",
                      "aws_internet_gateway": "igw", "aws_route_table": "rtb"}[item["type"]]
            values["id"] = f"{prefix}-{abs(hash(item['address'])) % 16**12:012x}"
        if item["type"] == "aws_cognito_user_pool":
            values["id"] = pool_id
        module.append({"mode": item["mode"], "type": item["type"], "address": item["address"], "values": values})
    return {"values": {"root_module": {"resources": module}}}


def test_teardown_records_the_pool_by_id():
    found = blueprint_resources(_state("web"), account_id=ACCOUNT, name_suffix=suffix(plan("web")))
    assert found.user_pools == ("us-east-1_AbCdEf123",)


def test_teardown_refuses_a_foreign_pool():
    state = _state("web")
    pool = next(item for item in state["values"]["root_module"]["resources"] if item["type"] == "aws_cognito_user_pool")
    pool["values"]["name"] = "someone-elses-users"
    with pytest.raises(NovaTeardownError):
        blueprint_resources(state, account_id=ACCOUNT, name_suffix=suffix(plan("web")))


def test_teardown_confirms_the_pool_is_gone_by_listing_pools():
    class Pools:
        def __init__(self, *pages):
            self.pages = list(pages)

        def list_user_pools(self, **kwargs):
            assert kwargs["MaxResults"] == 60
            return self.pages.pop(0)

    found = blueprint_resources(_state("web"), account_id=ACCOUNT, name_suffix=suffix(plan("web")))
    only_pool = type(found)(**{**{key: () for key in found.__dataclass_fields__}, "user_pools": found.user_pools})

    def verify(cognito):
        return verify_blueprint_teardown(only_pool, dynamodb=None, s3=None, sqs=None, lambda_client=None, iam=None,
                                         expected_bucket_owner=ACCOUNT, cognito=cognito)

    present = verify(Pools({"UserPools": [{"Id": "us-east-1_Other"}], "NextToken": "t"},
                           {"UserPools": [{"Id": "us-east-1_AbCdEf123"}]}))
    assert present["status"] == "TEARDOWN_INCOMPLETE"
    assert present["survivors"] == [{"kind": "user_pool", "name": "us-east-1_AbCdEf123", "code": "STILL_PRESENT"}]
    assert verify(Pools({"UserPools": [{"Id": "us-east-1_Other"}]}))["status"] == "DESTROYED_VERIFIED"

    class Denied:
        def list_user_pools(self, **_kwargs):
            raise ClientError({"Error": {"Code": "AccessDeniedException"}}, "ListUserPools")

    assert verify(Denied())["survivors"][0]["code"] == "UNVERIFIED"
