"""Application settings: plain variables, and secrets that stay in the customer's account."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from pathlib import Path

import pytest
import yaml
from botocore.exceptions import ClientError
from davdeploy.app_settings import (
    SECRETS_SESSION_PREFIX,
    AppSecretReference,
    AppSettingsBinding,
    AppSettingsError,
    app_settings_binding,
    parse_secret_arn,
    secret_name,
    secrets_session_policy,
    validate_name,
    validate_variables,
)
from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
from davdeploy.generated_plan_container_policy import (
    SERVICE_ADDRESS,
    WORKER_ADDRESS,
    check_container_blueprint,
)
from davdeploy.models import (
    AuditEvent,
    CloudConnection,
    InfrastructurePlan,
    InfrastructurePlanRevision,
    ProjectAppSettings,
)
from davdeploy.nova_apply_access import (
    build_nova_apply_role_policy,
    build_nova_apply_secrets_policy,
    build_nova_workload_boundary_policy,
)
from davdeploy.nova_blueprints import blueprint_name_suffix, compile_blueprint
from davdeploy.nova_container_image_push import container_image_push_block
from davdeploy.security import Principal
from test_container_worker_blueprint import SELECTION, context
from test_product import founder, make_service, workspace_admin

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "container-worker"
ACCOUNT = "654654474502"
WORKLOAD = "davdeploy-c17534630b5dfcafebe9"
ARN = f"arn:aws:secretsmanager:us-east-1:{ACCOUNT}:secret:{WORKLOAD}/app/API_KEY-AbCdEf"
CONNECTION_ID = "3964addb-9f00-4c87-b829-2c3cd3b0b48c"
SETTINGS = AppSettingsBinding((("APP_MODE", "live"), ("GREETING", "hello")), (AppSecretReference("API_KEY", ARN),))


def test_application_settings_and_secret_operations_are_tenant_scoped():
    service, db = make_service()
    project = service.create_project(
        founder(), "tenant-settings", "https://github.com/example/tenant-settings"
    )
    foreign_admin = Principal("foreign-admin", "org-foreign", "administrator")

    with pytest.raises(PermissionError, match="project not found in this organization"):
        service.app_settings_detail(foreign_admin, project.id)
    with pytest.raises(PermissionError, match="project not found in this organization"):
        service.set_app_variables(foreign_admin, project.id, {"APP_MODE": "private"})
    with pytest.raises(PermissionError, match="project not found in this organization"):
        service.put_app_secret(foreign_admin, project.id, "API_KEY", "never-persist-this")
    with pytest.raises(PermissionError, match="project not found in this organization"):
        service.delete_app_secret(foreign_admin, project.id, "API_KEY")

    db.close()


# --- validation -------------------------------------------------------------------


@pytest.mark.parametrize("name", ["PORT", "AWS_REGION", "DATABASE_URL", "REDIS_HOST", "QUEUE_URL", "lower",
                                  "1ST", "A" * 65, "TOKEN_SECRET_ARN", "BEDROCK_MODEL_ID", ""])
def test_names_the_blueprints_or_runtimes_own_are_refused(name):
    with pytest.raises(AppSettingsError):
        validate_name(name)


def test_variables_are_bounded_text_sorted_by_name():
    assert list(validate_variables({"ZED": "1", "APP_MODE": "live"})) == ["APP_MODE", "ZED"]
    with pytest.raises(AppSettingsError):
        validate_variables({"BIG": "x" * 4097})
    with pytest.raises(AppSettingsError):
        validate_variables({f"V{index}": "x" for index in range(51)})
    with pytest.raises(AppSettingsError):
        validate_variables({"NUL": "a\x00b"})
    with pytest.raises(AppSettingsError, match="looks like a secret"):
        validate_variables({"STRIPE_API_KEY": "sk_live"})


def test_a_secret_reference_is_only_the_names_own_application_secret():
    assert parse_secret_arn(ARN) == {"region": "us-east-1", "account": ACCOUNT, "workload": WORKLOAD, "name": "API_KEY"}
    assert secret_name(WORKLOAD, "API_KEY") == f"{WORKLOAD}/app/API_KEY"
    for arn in (ARN.replace("API_KEY", "OTHER"), "arn:aws:secretsmanager:us-east-1:654654474502:secret:rds!cluster-x-AbCdEf",
                ARN.replace("/app/", "/")):
        with pytest.raises(AppSettingsError):
            AppSecretReference("API_KEY", arn)


def test_a_plan_request_binds_references_never_values_and_is_checked_again():
    document = {"app_settings": SETTINGS.document()}
    assert document["app_settings"] == {
        "variables": {"APP_MODE": "live", "GREETING": "hello"},
        "secrets": [{"name": "API_KEY", "secret_arn": ARN}],
    }
    assert app_settings_binding(document) == SETTINGS
    assert app_settings_binding({}) is None
    for broken in ({"variables": {}, "secrets": []}, {"variables": {"API_KEY": "x"}, "secrets": document["app_settings"]["secrets"]},
                   {"variables": {}, "secrets": [{"name": "API_KEY", "secret_arn": ARN, "value": "leak"}]}):
        with pytest.raises(AppSettingsError):
            app_settings_binding({"app_settings": broken})


def test_a_secret_saved_for_another_account_region_or_environment_must_be_saved_again():
    SETTINGS.check_target(ACCOUNT, "us-east-1", WORKLOAD)
    for target in ((ACCOUNT, "eu-west-1", WORKLOAD), ("123456789012", "us-east-1", WORKLOAD),
                   (ACCOUNT, "us-east-1", "davdeploy-" + "0" * 20)):
        with pytest.raises(AppSettingsError, match="save it again"):
            SETTINGS.check_target(*target)


# --- the container blueprints -----------------------------------------------------


def test_the_container_service_and_worker_get_the_variables_and_secrets_by_arn():
    proposal = compile_blueprint(SELECTION, context(app_settings=SETTINGS))
    service = next(item for item in proposal.resources if item.resource_type == "aws_ecs_express_gateway_service")
    container = service.arguments["primary_container"][0]
    assert container["environment"][-2:] == [{"name": "APP_MODE", "value": "live"}, {"name": "GREETING", "value": "hello"}]
    assert container["secret"] == [{"name": "API_KEY", "value_from": ARN}]
    task = next(item for item in proposal.resources if item.resource_type == "aws_ecs_task_definition")
    definition = json.loads(task.arguments["container_definitions"])[0]
    assert {"name": "APP_MODE", "value": "live"} in definition["environment"]
    assert definition["secrets"] == [{"name": "API_KEY", "valueFrom": ARN}]
    assert "hello" not in json.dumps(definition["secrets"])


def test_without_settings_the_blueprint_is_unchanged():
    assert compile_blueprint(SELECTION, context()) == compile_blueprint(SELECTION, context(app_settings=None))


def _with_settings(document: dict, proposal_document: dict, *, value="live", arn=ARN) -> None:
    """The real worker plan and proposal, as they are with two variables and one secret."""
    variables = [{"name": "APP_MODE", "value": value}, {"name": "GREETING", "value": "hello"}]
    secrets = [{"name": "API_KEY", "value_from": arn}]
    for resource in proposal_document["resources"]:
        if resource["resource_type"] == "aws_ecs_express_gateway_service":
            container = resource["arguments"]["primary_container"][0]
            container["environment"] = [*container["environment"], {"name": "APP_MODE", "value": "live"},
                                        {"name": "GREETING", "value": "hello"}]
            container["secret"] = [{"name": "API_KEY", "value_from": ARN}]
    changes = [change["change"]["after"] for change in document["resource_changes"]
               if change["address"] in {SERVICE_ADDRESS, WORKER_ADDRESS.replace("service.worker", "task_definition.worker_task"),
                                        "aws_ecs_task_definition.worker_task"}]
    planned = [item["values"] for item in document["planned_values"]["root_module"]["resources"]
               if item["address"] in {SERVICE_ADDRESS, "aws_ecs_task_definition.worker_task"}]
    for values in [*changes, *planned]:
        if "primary_container" in values:
            values["primary_container"][0]["environment"] += variables
            values["primary_container"][0]["secret"] = secrets
        else:
            definitions = json.loads(values["container_definitions"])
            definitions[0]["environment"] = sorted([*definitions[0]["environment"], *variables], key=lambda item: item["name"])
            definitions[0]["secrets"] = [{"name": "API_KEY", "valueFrom": arn}]
            values["container_definitions"] = json.dumps(definitions)
    for resource in document["configuration"]["root_module"]["resources"]:
        if resource["address"] == SERVICE_ADDRESS:
            expression = resource["expressions"]["primary_container"][0]
            expression["environment"] += [{"name": {"constant_value": item["name"]}, "value": {"constant_value": item["value"]}}
                                          for item in variables]
            expression["secret"] = [{"name": {"constant_value": "API_KEY"}, "value_from": {"constant_value": arn}}]


def _findings(document: dict, proposal_document: dict) -> set[tuple[str, str]]:
    proposal = GeneratedDeploymentProposal.model_validate(proposal_document)
    block = container_image_push_block(proposal)
    findings, _ = check_container_blueprint(
        document, tuple(document["planned_values"]["root_module"]["resources"]), account_id=ACCOUNT,
        region="us-east-1", proposal=proposal,
        trusted_configuration={"resource": {"terraform_data": {"container_image_push": block[0]}}},
    )
    return {(severity, code) for severity, code, *_ in findings}


def _fixture() -> tuple[dict, dict]:
    return (json.loads((FIXTURES / "plan.json").read_text()), json.loads((FIXTURES / "proposal.json").read_text()))


def test_the_policy_accepts_exactly_the_compiled_settings():
    document, proposal = _fixture()
    _with_settings(document, proposal)
    assert {severity for severity, _ in _findings(document, proposal)} == {"review"}


def test_a_plan_with_settings_is_still_priced_as_the_blueprint():
    # Found live: pricing checked the shape without the proposal, saw unexpected settings and
    # left the plan without cost evidence, so it could never be approved.
    from davdeploy.generated_plan_container_policy import container_blueprint_shape_valid

    document, proposal = _fixture()
    resources = tuple(document["planned_values"]["root_module"]["resources"])
    assert container_blueprint_shape_valid(document, resources, region="us-east-1")
    _with_settings(document, proposal)
    resources = tuple(document["planned_values"]["root_module"]["resources"])
    assert container_blueprint_shape_valid(document, resources, region="us-east-1")


def test_the_policy_denies_a_changed_value_or_a_secret_the_workload_does_not_own():
    document, proposal = _fixture()
    _with_settings(document, proposal, value="tampered")
    assert ("deny", "container_definition_invalid") in _findings(document, proposal)
    document, proposal = _fixture()
    foreign = f"arn:aws:secretsmanager:us-east-1:{ACCOUNT}:secret:prod/database-AbCdEf"
    _with_settings(document, proposal, arn=foreign)
    assert ("deny", "container_definition_invalid") in _findings(document, proposal)


def test_the_policy_denies_settings_the_proposal_does_not_have():
    document, proposal = _fixture()
    _with_settings(document, deepcopy(proposal))
    assert ("deny", "container_definition_invalid") in _findings(document, proposal)


# --- the customer's stack and DavDeploy's session ---------------------------------


class _Loader(yaml.SafeLoader):
    pass


for _tag in ("!Ref", "!Sub", "!GetAtt"):
    _Loader.add_constructor(_tag, lambda loader, node: loader.construct_scalar(node))


def _template() -> dict:
    return yaml.load((ROOT / "infrastructure/cloudformation/customer-nova-apply-role.yaml").read_text(), Loader=_Loader)


def test_the_deploy_role_stack_lets_davdeploy_manage_only_application_secrets():
    resources = _template()["Resources"]
    policy = resources["NovaApplySecretsPolicy"]["Properties"]
    assert policy["Roles"] == ["NovaApplyRole"]
    resource = "arn:${AWS::Partition}:secretsmanager:*:${AWS::AccountId}:secret:davdeploy-*/app/*"
    assert policy["PolicyDocument"]["Statement"][0]["Resource"] == resource
    worker_parameters = [
        item for item in resources["EcsTaskExecutionRole"]["Properties"]["Policies"]
        if item["PolicyName"] == "davdeployWorkerDatabaseParametersRead"
    ]
    assert worker_parameters[0]["PolicyDocument"]["Statement"] == [{
        "Effect": "Allow", "Action": "ssm:GetParameters", "Resource": [
            "arn:${AWS::Partition}:ssm:*:${AWS::AccountId}:parameter/davdeploy-*-database-host",
            "arn:${AWS::Partition}:ssm:*:${AWS::AccountId}:parameter/davdeploy-*-database-secret-arn",
        ],
    }]
    for role in ("EcsTaskExecutionRole", "Ec2InstanceRole"):
        reads = [item for item in resources[role]["Properties"]["Policies"] if item["PolicyName"] == "davdeployAppSecretRead"]
        assert reads[0]["PolicyDocument"]["Statement"] == [
            {"Effect": "Allow", "Action": "secretsmanager:GetSecretValue", "Resource": resource}]
    role_arn = f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-{CONNECTION_ID}"
    assert build_nova_apply_secrets_policy(role_arn)["Statement"][0]["Resource"] == (
        f"arn:aws:secretsmanager:*:{ACCOUNT}:secret:davdeploy-*/app/*")
    boundary = build_nova_workload_boundary_policy(ACCOUNT)
    assert any(f"arn:aws:secretsmanager:*:{ACCOUNT}:secret:davdeploy-*/app/*" in (item.get("Resource") or [])
               for item in boundary["Statement"])


def test_the_ceiling_lets_the_secrets_session_through_and_the_session_is_one_workloads_secrets():
    import fnmatch

    document = build_nova_apply_role_policy(f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-{CONNECTION_ID}")
    ceiling = next(statement for statement in document["Statement"] if "NotAction" in statement)["NotAction"]
    assert any(fnmatch.fnmatchcase("secretsmanager:PutSecretValue", pattern) for pattern in ceiling)
    assert len(json.dumps(document, separators=(",", ":"))) < 10_240
    session = secrets_session_policy(ACCOUNT, "us-east-1", WORKLOAD)
    assert session["Statement"][0]["Resource"] == f"arn:aws:secretsmanager:us-east-1:{ACCOUNT}:secret:{WORKLOAD}/app/*"
    assert "secretsmanager:GetSecretValue" not in session["Statement"][0]["Action"]
    bootstrap = (ROOT / "infrastructure/terraform/terraform-operations-bootstrap/main.tf").read_text()
    block = bootstrap[bootstrap.index('resource "aws_iam_policy" "api_spend_alerts"'):][:1400]
    assert f'"{SECRETS_SESSION_PREFIX}*"' in block


# --- the product service ----------------------------------------------------------


class FakeSecrets:
    def __init__(self, refuse=None):
        self.secrets: dict[str, str] = {}
        self.calls: list[tuple] = []
        self.refuse = refuse

    def _arn(self, name):
        return f"arn:aws:secretsmanager:us-east-1:{ACCOUNT}:secret:{name}-AbCdEf"

    def put_secret_value(self, *, SecretId, SecretString):
        if self.refuse:
            raise ClientError({"Error": {"Code": self.refuse}}, "PutSecretValue")
        if SecretId not in self.secrets:
            raise ClientError({"Error": {"Code": "ResourceNotFoundException"}}, "PutSecretValue")
        self.secrets[SecretId] = SecretString
        self.calls.append(("put", SecretId))
        return {"ARN": self._arn(SecretId), "VersionId": "v2"}

    def create_secret(self, *, Name, SecretString, Description, Tags):
        self.secrets[Name] = SecretString
        self.calls.append(("create", Name, Tags))
        return {"ARN": self._arn(Name), "VersionId": "v1"}

    def delete_secret(self, *, SecretId, ForceDeleteWithoutRecovery):
        self.calls.append(("delete", SecretId, ForceDeleteWithoutRecovery))


def _service(secrets=None):
    service, db = make_service()
    project = service.create_project(founder(), "settings-project", "https://github.com/acme/app")
    db.add(CloudConnection(id=CONNECTION_ID, organization_id=project.organization_id, display_name="aws",
                           account_id=ACCOUNT, external_id_secret_ref="ref", setup_state="VERIFIED"))
    plan = InfrastructurePlan(organization_id=project.organization_id, project_id=project.id,
                              creator_subject="someone", title="plan")
    db.add(plan)
    db.flush()
    db.add(InfrastructurePlanRevision(
        infrastructure_plan_id=plan.id, organization_id=project.organization_id, revision_number=1,
        content={"target": {"connection_id": CONNECTION_ID, "account_id": ACCOUNT, "region": "us-east-1"}},
        content_digest="0" * 64))
    db.commit()
    fake = secrets or FakeSecrets()
    service.secrets_client_factory = lambda connection, account, region, workload: fake
    return service, db, project, fake


def _workload(project) -> str:
    return "davdeploy-" + blueprint_name_suffix(ACCOUNT, "us-east-1", project.organization_id, project.id, None)


def test_a_secret_value_goes_to_the_customers_account_and_davdeploy_keeps_only_its_reference():
    service, db, project, fake = _service()
    result = service.put_app_secret(workspace_admin(), project.id, "API_KEY", "s3cr3t-value")
    workload = _workload(project)
    assert fake.secrets == {f"{workload}/app/API_KEY": "s3cr3t-value"}
    assert fake.calls[0][0] == "create" and {"Key": "ManagedBy", "Value": "davdeploy"} in fake.calls[0][2]
    assert result["secrets"][0]["secret_arn"].startswith(f"arn:aws:secretsmanager:us-east-1:{ACCOUNT}:secret:{workload}/app/API_KEY-")
    assert result["secret_values_stored_by_davdeploy"] is False
    stored = json.dumps([db.get(ProjectAppSettings, project.id).secrets,
                         [event.detail for event in db.query(AuditEvent).all()]], default=str)
    assert "s3cr3t-value" not in stored and "s3cr3t-value" not in json.dumps(result)
    # Setting it again writes a new version of the same secret.
    service.put_app_secret(workspace_admin(), project.id, "API_KEY", "rotated")
    assert fake.calls[-1] == ("put", f"{workload}/app/API_KEY")
    assert len(db.get(ProjectAppSettings, project.id).secrets) == 1


def test_variables_and_secrets_are_bound_into_the_next_plan_request():
    service, _db, project, _ = _service()
    admin = workspace_admin()
    service.set_app_variables(admin, project.id, {"APP_MODE": "live"})
    service.put_app_secret(admin, project.id, "API_KEY", "value")
    request: dict = {}
    service._bind_app_settings(project.id, {"account_id": ACCOUNT, "region": "us-east-1"},
                               project.organization_id, request)
    binding = app_settings_binding(request)
    assert binding.variables == (("APP_MODE", "live"),) and [item.name for item in binding.secrets] == ["API_KEY"]
    assert "value" not in json.dumps(request["app_settings"]["secrets"])
    with pytest.raises(AppSettingsError, match="save it again"):
        service._bind_app_settings(project.id, {"account_id": ACCOUNT, "region": "eu-west-1"},
                                   project.organization_id, {})


def test_a_name_is_either_a_variable_or_a_secret_and_only_administrators_change_them():
    service, _db, project, _ = _service()
    admin = workspace_admin()
    service.set_app_variables(admin, project.id, {"SERVICE_URL": "x"})
    with pytest.raises(AppSettingsError, match="plain variable"):
        service.put_app_secret(admin, project.id, "SERVICE_URL", "value")
    service.set_app_variables(admin, project.id, {})
    service.put_app_secret(admin, project.id, "SERVICE_URL", "value")
    with pytest.raises(AppSettingsError, match="already a secret"):
        service.set_app_variables(admin, project.id, {"SERVICE_URL": "x"})
    with pytest.raises(PermissionError):
        service.set_app_variables(founder(), project.id, {"OTHER": "x"})


def test_deleting_a_secret_removes_it_from_the_customers_account():
    service, db, project, fake = _service()
    service.put_app_secret(workspace_admin(), project.id, "API_KEY", "value")
    arn = db.get(ProjectAppSettings, project.id).secrets[0]["secret_arn"]
    result = service.delete_app_secret(workspace_admin(), project.id, "API_KEY")
    assert fake.calls[-1] == ("delete", arn, True) and result["secrets"] == []


def test_an_earlier_deploy_role_stack_names_its_one_update():
    from davdeploy.app_settings_service import AppSettingsRoleUpdateRequired

    service, _db, project, _ = _service(FakeSecrets(refuse="AccessDeniedException"))
    service._deploy_role_update = lambda connection: {"stack_name": f"davdeploy-NovaApply-{connection.id}"}
    with pytest.raises(AppSettingsRoleUpdateRequired) as raised:
        service.put_app_secret(workspace_admin(), project.id, "API_KEY", "value")
    assert raised.value.role_update == {"stack_name": f"davdeploy-NovaApply-{CONNECTION_ID}"}


def test_a_project_without_a_planned_target_cannot_store_secrets_yet():
    service, _ = make_service()
    project = service.create_project(founder(), "no-target", "https://github.com/acme/app")
    with pytest.raises(AppSettingsError, match="AWS account and region"):
        service.put_app_secret(workspace_admin(), project.id, "API_KEY", "value")


def test_the_api_never_returns_or_logs_a_secret_value():
    from davdeploy.domain import AppSecretRequest

    assert "hidden" not in repr(AppSecretRequest(value="hidden"))
    main = (ROOT / "apps/api/src/davdeploy/main.py").read_text()
    route = main[main.index('@app.put("/api/v1/projects/{project_id}/app-settings/secrets/{name}")'):][:900]
    assert re.search(r"put_app_secret\(principal, project_id, name, request\.value\)", route)


# --- the serverless blueprint -----------------------------------------------------


def test_a_serverless_function_gets_the_variables_and_reads_each_secret_by_its_arn():
    from dataclasses import replace

    from davdeploy.generated_plan_policy import _check_iam_permissions
    from davdeploy.nova_blueprints import BlueprintSelection

    from tests.test_nova_blueprints import context as serverless_context

    arn = "arn:aws:secretsmanager:us-east-1:123456789012:secret:davdeploy-0123456789abcdef0123/app/API_KEY-AbCdEf"
    settings = AppSettingsBinding((("APP_MODE", "live"),), (AppSecretReference("API_KEY", arn),))
    selection = BlueprintSelection(blueprint="serverless-api-data-async-v1", memory_mb=256, timeout_seconds=30,
                                   rationale="Small HTTP service.")
    result = compile_blueprint(selection, replace(serverless_context(), app_settings=settings))
    resources = {item.resource_id: item for item in result.resources}
    variables = resources["api-function"].arguments["environment"][0]["variables"]
    assert variables["APP_MODE"] == "live" and variables["API_KEY_SECRET_ARN"] == arn
    policy = json.loads(resources["runtime-policy"].arguments["policy"])
    assert {"Effect": "Allow", "Action": ["secretsmanager:GetSecretValue"], "Resource": [arn]} in policy["Statement"]
    findings: list = []
    _check_iam_permissions(policy, "aws_iam_role_policy.runtime_policy", "123456789012", findings)
    assert [item for item in findings if getattr(item, "decision", "") == "DENY"] == []
    import fnmatch

    boundary = build_nova_workload_boundary_policy("123456789012")["Statement"]
    assert any("secretsmanager:GetSecretValue" in item["Action"] and any(
        fnmatch.fnmatchcase(arn, pattern) for pattern in item["Resource"]) for item in boundary
        if isinstance(item.get("Resource"), list))


# --- the virtual machine blueprint ------------------------------------------------


def _vm_fixture(settings: dict | None):
    from davdeploy.generated_plan_vm_policy import check_vm_blueprint
    from davdeploy.nova_vm_blueprint import vm_user_data

    root = ROOT / "tests" / "fixtures" / "vm-web-service"
    document = json.loads((root / "plan.json").read_text())
    proposal_document = json.loads((root / "proposal.json").read_text())
    if settings is not None:
        proposal_document["app_settings"] = settings
    proposal = GeneratedDeploymentProposal.model_validate(proposal_document)
    template = next(item for item in proposal.resources if item.resource_type == "aws_launch_template")
    user_data = vm_user_data(template.arguments["description"], proposal.app_settings)
    for item in [*document["planned_values"]["root_module"]["resources"],
                 *({"address": change["address"], "values": change["change"]["after"]}
                   for change in document["resource_changes"])]:
        if item["address"] == "aws_instance.vm":
            item["values"]["user_data_base64"] = user_data
    block = container_image_push_block(proposal)
    findings, _ = check_vm_blueprint(
        document, tuple(document["planned_values"]["root_module"]["resources"]), region="us-east-1",
        proposal=proposal, trusted_configuration={"resource": {"terraform_data": {"container_image_push": block[0]}}})
    return proposal, user_data, {(severity, code) for severity, code, *_ in findings}


def test_the_vm_boot_script_exports_variables_and_reads_secrets_with_the_instance_role():
    import base64

    settings = {"variables": {"GREETING": "it's live"}, "secrets": [{"name": "API_KEY", "secret_arn": ARN}]}
    _, user_data, findings = _vm_fixture(settings)
    assert {severity for severity, _ in findings} == {"review"}
    script = base64.b64decode(user_data).decode()
    assert "export GREETING='it'\"'\"'s live'" in script
    assert f"--secret-id {ARN} --query SecretString" in script
    assert " --env API_KEY --env GREETING " in script
    # Earlier proposals, with no settings, keep their exact document and boot script.
    unchanged, plain, plain_findings = _vm_fixture(None)
    assert "app_settings" not in unchanged.model_dump(mode="json")
    assert "--env API_KEY" not in base64.b64decode(plain).decode()
    assert {severity for severity, _ in plain_findings} == {"review"}


def test_the_vm_policy_refuses_a_secret_of_another_workload():
    other = ARN.replace(WORKLOAD, "davdeploy-" + "0" * 20)
    _, _, findings = _vm_fixture({"variables": {}, "secrets": [{"name": "API_KEY", "secret_arn": other}]})
    assert ("deny", "vm_app_settings_invalid") in findings


# --- the Kubernetes blueprint -----------------------------------------------------


def test_the_kubernetes_step_copies_secrets_into_one_secret_the_deployment_names():
    from davdeploy import kubernetes_workload as kube
    from davdeploy.app_settings import encode_settings
    from test_eks_blueprint import IMAGE, TARGET, FakeApi

    argument = encode_settings(SETTINGS.document())
    settings = kube.decode_settings(argument)
    assert settings == SETTINGS
    api = FakeApi(lambda method, path: (200, {"status": {"updatedReplicas": 1, "availableReplicas": 1}}))
    read = []
    kube.apply_workload(api, IMAGE, 8000, "/healthz", TARGET, "sg-0123456789abcdef0", settings=settings,
                        read_secret=lambda arn: read.append(arn) or "s3cr3t", sleep=lambda _: None)
    assert read == [ARN]
    method, path, secret, _ = api.calls[0]
    assert (method, path) == ("PATCH", "/api/v1/namespaces/default/secrets/app-settings?fieldManager=davdeploy&force=true")
    assert secret["data"] == {"API_KEY": "czNjcjN0"}
    deployment = next(body for _, path, body, _ in api.calls if "/deployments/app" in path and body)
    environment = deployment["spec"]["template"]["spec"]["containers"][0]["env"]
    assert environment == [
        {"name": "PORT", "value": "8000"},
        {"name": "API_KEY", "valueFrom": {"secretKeyRef": {"name": "app-settings", "key": "API_KEY"}}},
        {"name": "APP_MODE", "value": "live"}, {"name": "GREETING", "value": "hello"},
    ]
    assert "s3cr3t" not in json.dumps(deployment)
    for broken in ("not base64!", encode_settings({"variables": {}, "secrets": [{"name": "API_KEY", "secret_arn": "x"}]})):
        with pytest.raises(kube.KubernetesWorkloadError):
            kube.decode_settings(broken)


def test_without_secrets_the_step_removes_any_earlier_settings_secret():
    from davdeploy import kubernetes_workload as kube
    from test_eks_blueprint import IMAGE, TARGET, FakeApi

    api = FakeApi(lambda method, path: (404, {}) if method == "DELETE" else (
        200, {"status": {"updatedReplicas": 1, "availableReplicas": 1}}))
    kube.apply_workload(api, IMAGE, 8000, "/healthz", TARGET, "sg-0123456789abcdef0", sleep=lambda _: None)
    assert api.calls[0][:2] == ("DELETE", "/api/v1/namespaces/default/secrets/app-settings")


def test_a_kubernetes_plan_binds_the_settings_into_its_fixed_step():
    from davdeploy.app_settings import encode_settings
    from davdeploy.nova_container_image_push import kubernetes_workload_blocks
    from test_eks_blueprint import proposal as eks_proposal

    plain = eks_proposal()
    with_settings = GeneratedDeploymentProposal.model_validate(
        {**plain.model_dump(mode="json"), "app_settings": SETTINGS.document()})
    step = kubernetes_workload_blocks(with_settings)["kubernetes_workload"]
    argument = encode_settings(SETTINGS.document())
    assert step["provisioner"][0]["local-exec"]["command"].endswith(" " + argument)
    assert argument in step["triggers_replace"]
    assert kubernetes_workload_blocks(plain)["kubernetes_workload"]["provisioner"][0]["local-exec"]["command"].count(" ") == (
        step["provisioner"][0]["local-exec"]["command"].count(" ") - 1)


def test_the_settings_page_can_name_the_stack_update_and_the_refusal_is_plain_text():
    service, _db, project, _ = _service()
    service._deploy_role_update = lambda connection: {"stack_name": f"davdeploy-NovaApply-{connection.id}"}
    assert service.app_settings_detail(founder(), project.id)["role_update"] == {
        "stack_name": f"davdeploy-NovaApply-{CONNECTION_ID}"}
    main = (ROOT / "apps/api/src/davdeploy/main.py").read_text()
    assert 'raise HTTPException(409, f"role_update_required: {error}")' in main



@pytest.mark.parametrize("name", ["customer-nova-apply-role.yaml", "customer-connect.yaml", "customer-discovery-role.yaml"])
def test_customer_templates_have_no_yaml_aliases_which_cloudformation_refuses(name):
    """#900 published a template with ``&id001`` anchors; CloudFormation rejected the stack update."""
    text = (ROOT / "infrastructure" / "cloudformation" / name).read_text()
    assert not re.search(r"(^|\s)[&*]id\d+", text)


# --- the health check path -----------------------------------------------------------------


def test_a_health_check_path_is_a_setting_bound_into_the_next_plan():
    # Found live: go-app serves /home and no /healthz, so every check of the default failed.
    service, _db, project, _ = _service()
    admin = workspace_admin()
    assert service.set_app_health_path(admin, project.id, "/home")["health_path"] == "/home"
    request: dict = {}
    service._bind_app_settings(project.id, {"account_id": ACCOUNT, "region": "us-east-1"},
                               project.organization_id, request)
    assert request["app_settings"] == {"variables": {}, "secrets": [], "health_path": "/home"}
    assert app_settings_binding(request).health_path == "/home"
    for bad in ("home", "/a//b", "/../etc", "/" + "a" * 200, "/a?b"):
        with pytest.raises(AppSettingsError):
            service.set_app_health_path(admin, project.id, bad)
    assert service.set_app_health_path(admin, project.id, None)["health_path"] is None
    empty: dict = {}
    service._bind_app_settings(project.id, {"account_id": ACCOUNT, "region": "us-east-1"},
                               project.organization_id, empty)
    assert "app_settings" not in empty


def test_the_health_check_path_replaces_the_images_own_and_settings_without_it_keep_their_digest():
    from davdeploy.app_settings import AppSettingsBinding
    from davdeploy.generated_deployment_contract import AppSettingsDocument

    from tests.test_container_web_service_blueprint import SELECTION, context

    plain = compile_blueprint(SELECTION, context())
    probed = compile_blueprint(SELECTION, context(app_settings=AppSettingsBinding(health_path="/home")))
    service = next(r for r in probed.resources if r.resource_type == "aws_ecs_express_gateway_service")
    assert service.arguments["health_check_path"] == "/home"
    assert next(item for item in probed.health_assertions).path == "/home"
    assert next(item for item in plain.health_assertions).path == "/healthz"
    assert AppSettingsDocument(variables={"A": "b"}).model_dump(mode="json") == {"variables": {"A": "b"}, "secrets": []}
    assert AppSettingsDocument(health_path="/home").model_dump(mode="json")["health_path"] == "/home"
