"""The container blueprint with every add-on: PostgreSQL, a cache, sign-in, private uploads and a worker.

The fixture is a real ``terraform show -json`` plan (AWS provider 6.75.0) of the composition
the pinned fitness-backend asks for. Before this, the hosted plan of that composition was
refused with 12 policy codes, although each add-on was offered and compiled.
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
from davdeploy.generated_plan_ownership import (
    PlanOwnershipScope,
    UntaggedResourceOwnershipRecord,
    inject_trusted_ownership_tags,
)
from davdeploy.generated_plan_policy import evaluate_generated_plan_policy
from davdeploy.nova_blueprints import BlueprintContext, BlueprintSelection, compile_blueprint
from davdeploy.nova_container_blueprint import ContainerImageBinding

FIXTURES = Path(__file__).parent / "fixtures" / "container-full"
ACCOUNT = "654654474502"
SCOPE = PlanOwnershipScope(organization_id="org-full", workspace_id="ws-full", project_id="project-full",
                           plan_id="plan-full", revision_id="revision-full")
UPLOAD_GRANT = "aws_iam_role_policy.task_upload_access"
SECRET_GRANT = "aws_iam_role_policy.task_db_secret_access"


def plan() -> dict:
    return json.loads((FIXTURES / "plan.json").read_text())


def _codes(document: dict) -> dict[str, set[str]]:
    proposal = GeneratedDeploymentProposal.model_validate_json((FIXTURES / "proposal.json").read_text())
    untagged = tuple(UntaggedResourceOwnershipRecord(address=address, resource_type=kind)
                     for address, kind in json.loads((FIXTURES / "untagged.json").read_text()))
    result = evaluate_generated_plan_policy(
        document, proposal, expected_account_id=ACCOUNT, expected_region="us-east-1", ownership_scope=SCOPE,
        trusted_configuration=json.loads((FIXTURES / "configuration.json").read_text()),
        untagged_resource_ownership=untagged)
    codes: dict[str, set[str]] = {}
    for finding in result.findings:
        codes.setdefault(finding.severity.value if hasattr(finding.severity, "value") else str(finding.severity),
                         set()).add(finding.code)
    return codes


def _set(document: dict, address: str, field: str, value) -> dict:
    """The same change in the planned values and in the resource change."""
    document = deepcopy(document)
    for item in document["planned_values"]["root_module"]["resources"]:
        if item["address"] == address:
            item["values"][field] = value
    for item in document["resource_changes"]:
        if item["address"] == address:
            item["change"]["after"][field] = value
    return document


def _policy(document: dict, address: str) -> dict:
    item = next(i for i in document["planned_values"]["root_module"]["resources"] if i["address"] == address)
    return json.loads(item["values"]["policy"])


def test_the_full_composition_needs_only_review():
    codes = _codes(plan())
    assert "deny" not in codes, codes.get("deny")


def test_the_task_role_keeps_its_private_uploads_tag():
    role = next(i for i in plan()["planned_values"]["root_module"]["resources"]
                if i["address"] == "aws_iam_role.task_role")
    assert role["values"]["tags"]["DavDeployPrivateUploads"] == "true"
    assert role["values"]["tags"]["DavDeployProject"] == SCOPE.tags()["DavDeployProject"]


def test_a_widened_uploads_grant_is_judged_by_the_general_rules_again():
    document = plan()
    grant = _policy(document, UPLOAD_GRANT)
    grant["Statement"][0]["Resource"] = "*"
    codes = _codes(_set(document, UPLOAD_GRANT, "policy", json.dumps(grant)))
    assert {"iam_data_resource_unbounded", "container_upload_role_invalid"} <= codes["deny"]


def test_an_unconditioned_database_secret_read_is_judged_by_the_general_rules_again():
    document = plan()
    grant = _policy(document, SECRET_GRANT)
    del grant["Statement"][0]["Condition"]
    codes = _codes(_set(document, SECRET_GRANT, "policy", json.dumps(grant)))
    assert {"iam_secret_value_read_unbound", "container_worker_database_secret_invalid"} <= codes["deny"]


def test_the_exact_grant_on_another_role_is_refused():
    codes = _codes(_set(plan(), UPLOAD_GRANT, "role", "someone-elses-role"))
    assert "container_upload_role_invalid" in codes["deny"]


@pytest.mark.parametrize("field,value", [("name", "another-parameter"), ("tier", "Advanced")])
def test_a_worker_database_parameter_outside_its_shape_is_refused(field, value):
    codes = _codes(_set(plan(), "aws_ssm_parameter.database_host", field, value))
    assert "container_database_parameter_invalid" in codes["deny"]


def test_uploads_need_a_tls_deny_that_lets_aws_services_through():
    document = plan()
    address = "aws_s3_bucket_policy.uploads_policy"
    policy = _policy(document, address)
    policy["Statement"][0]["Condition"] = {"Bool": {"aws:SecureTransport": "false"}}
    codes = _codes(_set(document, address, "policy", json.dumps(policy)))
    assert {"s3_secure_transport_policy_incomplete", "container_upload_policy_invalid"} <= codes["deny"]


def test_computed_encryption_fields_are_accepted_only_for_aes256():
    document = deepcopy(plan())
    address = "aws_s3_bucket_server_side_encryption_configuration.uploads_encryption"
    for item in document["resource_changes"]:
        if item["address"] == address:
            item["change"]["after"]["rule"][0]["apply_server_side_encryption_by_default"][0]["sse_algorithm"] = "aws:kms"
    assert "policy_critical_value_unknown" in _codes(document)["deny"]


def test_ownership_keeps_only_the_compilers_runtime_tags_on_roles():
    tagged = {"block": {"attributes": {"tags": {"type": ["map", "string"], "optional": True}}}}
    schema = {"provider_schemas": {"registry.terraform.io/hashicorp/aws": {"resource_schemas": {
        "aws_iam_role": tagged, "aws_s3_bucket": tagged}}}}
    runtime = {"DavDeployPrivateUploads": "true", "DavDeployRuntimeCapability": "polly-synthesize-speech"}
    config = {"resource": {
        "aws_iam_role": {"tasks": {"name": "r", "tags": {**runtime, "DavDeployProject": "forged", "team": "a"}},
                         "other": {"name": "o", "tags": {"DavDeployPrivateUploads": "yes"}}},
        "aws_s3_bucket": {"files": {"bucket": "b", "tags": dict(runtime)}},
    }}
    inject_trusted_ownership_tags(config, schema, SCOPE, remote_state_id="0b6f2a3e-1c4d-4e5f-8a9b-0c1d2e3f4a5b",
                                  remote_state_scope_sha256="c" * 64, expected_remote_state_scope_sha256="c" * 64)
    resources = config["resource"]
    assert resources["aws_iam_role"]["tasks"]["tags"] == {**runtime, "team": "a", **SCOPE.tags()}
    assert resources["aws_iam_role"]["other"]["tags"] == SCOPE.tags()
    assert resources["aws_s3_bucket"]["files"]["tags"] == SCOPE.tags()


def test_uploads_without_a_worker_compile_with_the_workload_boundary():
    context = BlueprintContext(
        account_id=ACCOUNT, region="us-east-1", project_id="p", revision_id="r", context_sha256="a" * 64,
        artifact_sha256="b" * 64, requirements=WorkloadRequirements(region="us-east-1", monthly_budget_minor=25000),
        required_capabilities=("relational_data", "identity", "file_storage"), organization_id="o",
        environment_id=None, connection_id="3964addb-9f00-4c87-b829-2c3cd3b0b48c",
        container_image=ContainerImageBinding("sha256:" + "5" * 64, 8000, "/healthz"), plan_run_id="run-1")
    proposal = compile_blueprint(BlueprintSelection(blueprint="container-postgres-v1", memory_mb=512,
                                                    rationale="uploads"), context)
    role = next(item for item in proposal.resources if item.resource_id == "task-role")
    assert role.arguments["permissions_boundary"].endswith("davdeployNovaWorkloadBoundary-3964addb-9f00-4c87-b829-2c3cd3b0b48c")


# Apply access: the live hosted plan of this composition got no apply scope.

def _apply_scope(document: dict):
    from davdeploy.nova_apply_access import (
        BlueprintApplyScope,
        build_nova_apply_access_policy,
        proposal_blueprint_flags,
    )

    proposal = GeneratedDeploymentProposal.model_validate_json((FIXTURES / "proposal.json").read_text())
    service = next(item for item in document["planned_values"]["root_module"]["resources"]
                   if item["type"] == "aws_ecs_express_gateway_service")
    return build_nova_apply_access_policy(document, account_id=ACCOUNT, region="us-east-1", blueprint_scope=(
        BlueprintApplyScope(name_suffix=service["values"]["service_name"].split("-")[1],
                            project_tag=SCOPE.tags()["DavDeployProject"],
                            **proposal_blueprint_flags({item.resource_type for item in proposal.resources}))))


def test_the_full_composition_gets_an_apply_scope_within_the_sts_limit():
    policy = _apply_scope(plan())
    document = policy.session_policy if hasattr(policy, "session_policy") else policy.document
    assert len(json.dumps(document, separators=(",", ":"))) <= 2048
    actions = {action for statement in document["Statement"]
               for action in ([statement["Action"]] if isinstance(statement.get("Action"), str)
                              else statement.get("Action") or [])}
    assert {"iam:*", "ssm:*", "s3:*", "rds:*", "sqs:*"} <= actions


def test_a_parameter_outside_the_workers_names_gets_no_apply_scope():
    from davdeploy.nova_apply_access import NovaApplyAccessPolicyError

    document = plan()
    name = next(item for item in document["resource_changes"]
                if item["address"] == "aws_ssm_parameter.database_host")["change"]["after"]["name"]
    with pytest.raises(NovaApplyAccessPolicyError):
        _apply_scope(_set(document, "aws_ssm_parameter.database_host", "name", name + "-other"))


def test_the_uploads_bucket_is_priced_with_davdeploys_bounds_when_the_customer_set_none():
    from davdeploy.generated_plan_container_policy import DEFAULT_CONTAINER_UPLOADS_S3_USAGE
    from davdeploy.generated_plan_pricing import _container_s3_usage_or_default

    revision = {"summary": {"selected_profile": "aws-app-runner"},
                "architecture": {"required_capabilities": ["relational_data", "identity", "file_storage"]}}
    assert _container_s3_usage_or_default(revision, None) == DEFAULT_CONTAINER_UPLOADS_S3_USAGE
    own = {"monthly_storage_gb": {"minimum": 0, "maximum": 1}}
    assert _container_s3_usage_or_default(revision, own) == own
    revision["architecture"]["required_capabilities"] = ["relational_data"]
    assert _container_s3_usage_or_default(revision, None) is None


def test_the_worker_can_read_and_deregister_its_task_definition():
    # AWS authorizes both only against "*": an ARN-scoped grant fails the apply.
    policy = _apply_scope(plan())
    document = policy.session_policy if hasattr(policy, "session_policy") else policy.document
    star = [statement for statement in document["Statement"] if statement.get("Resource") == "*"
            and "Condition" not in statement]
    from fnmatch import fnmatchcase

    granted = [action for statement in star for action in statement["Action"]]
    for action in ("ecs:DeregisterTaskDefinition", "ecs:DescribeTaskDefinition"):
        assert any(fnmatchcase(action, pattern) for pattern in granted)
    assert not any(fnmatchcase("ecs:DeleteTaskDefinitions", pattern) for pattern in granted)


def test_the_uploads_bucket_declares_no_object_lock_so_it_can_be_priced():
    from davdeploy.nova_container_blueprint import _upload_bucket_resources
    bucket = next(item for item in _upload_bucket_resources(account_id="111122223333", name="davdeploy-" + "a" * 20)
                  if item["resource_type"] == "aws_s3_bucket")
    assert bucket["arguments"]["object_lock_enabled"] is False


def _teardown(document: dict) -> dict:
    """The teardown of this composition: every planned resource deleted from its planned values."""
    import copy

    teardown = copy.deepcopy(document)
    for item in teardown["resource_changes"]:
        change = item["change"]
        change.update(before=change["after"], after=None, actions=["delete"], after_unknown={},
                      before_sensitive=change.get("after_sensitive") or {}, after_sensitive=False)
    return teardown


def test_the_worker_can_list_its_parameters():
    # Terraform reads a parameter back through DescribeParameters, which AWS authorizes only against "*".
    policy = _apply_scope(plan())
    document = policy.session_policy if hasattr(policy, "session_policy") else policy.document
    assert len(json.dumps(document, separators=(",", ":"))) <= 2048
    assert "ssm:DescribeParameters" in {
        action for statement in document["Statement"] if statement.get("Resource") == "*"
        and "Condition" not in statement for action in statement["Action"]}


def test_the_teardown_may_empty_the_tenants_own_uploads_bucket():
    assert _apply_scope(_teardown(plan()))


def test_the_teardown_may_not_force_delete_another_bucket():
    from davdeploy.nova_apply_access import NovaApplyAccessPolicyError

    teardown = _teardown(plan())
    bucket = next(item for item in teardown["resource_changes"] if item["address"] == "aws_s3_bucket.uploads")
    bucket["change"]["before"]["bucket"] = "someone-elses-bucket"
    with pytest.raises(NovaApplyAccessPolicyError):
        _apply_scope(teardown)


# A plan made over this composition's own deployed resources: AWS reports some settings back
# in another form. Found live when a failed deploy was planned again (project 5e8d6fbc).

def _refreshed(document: dict) -> dict:
    values = {item["address"]: item["values"] for item in document["planned_values"]["root_module"]["resources"]}
    role = values["aws_iam_role.task_role"]["name"]
    own = [{"name": item["name"], "policy": item.get("policy")} for item in values.values()
           if item.get("role") == role and "policy" in item]
    document = _set(document, "aws_iam_role.task_role", "inline_policy", own)
    document = _set(document, "aws_s3_bucket.uploads", "versioning", [{"enabled": False, "mfa_delete": False}])
    encryption = "aws_s3_bucket_server_side_encryption_configuration.uploads_encryption"
    rule = deepcopy(values[encryption]["rule"])
    rule[0]["apply_server_side_encryption_by_default"][0]["kms_master_key_id"] = ""
    document = _set(document, encryption, "rule", rule)
    return _set(document, "aws_cognito_user_pool.users", "email_configuration", [{
        "configuration_set": "", "email_sending_account": "COGNITO_DEFAULT", "from_email_address": "",
        "reply_to_email_address": "", "source_arn": ""}])


def test_a_plan_over_the_deployed_composition_passes():
    assert "deny" not in _codes(_refreshed(plan()))


def test_a_refreshed_task_role_may_not_report_a_grant_the_plan_does_not_make():
    document = _refreshed(plan())
    role = next(item for item in document["planned_values"]["root_module"]["resources"]
                if item["address"] == "aws_iam_role.task_role")["values"]
    extra = [*role["inline_policy"], {"name": role["name"] + "-admin", "policy": json.dumps(
        {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": "*", "Resource": "*"}]})}]
    assert "container_worker_role_invalid" in _codes(
        _set(document, "aws_iam_role.task_role", "inline_policy", extra)).get("deny", set())


def test_a_refreshed_bucket_may_not_report_versioning_enabled():
    document = _set(_refreshed(plan()), "aws_s3_bucket.uploads", "versioning", [{"enabled": True, "mfa_delete": False}])
    assert "container_upload_bucket_invalid" in _codes(document).get("deny", set())
