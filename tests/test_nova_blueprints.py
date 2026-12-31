from __future__ import annotations

import base64
import json
from dataclasses import replace

import pytest
from davdeploy.generated_deployment_contract import (
    RecoveryRequirement,
    WorkloadRequirements,
    terraform_resource_blocks,
)
from davdeploy.nova_blueprints import BlueprintContext, BlueprintSelection, compile_blueprint
from davdeploy.nova_plan_access import build_nova_plan_access_policy
from pydantic import ValidationError


def context(project="project-one"):
    return BlueprintContext(
        account_id="123456789012", region="us-east-1", project_id=project,
        revision_id="revision-1", context_sha256="a" * 64, artifact_sha256="b" * 64,
        requirements=WorkloadRequirements(region="us-east-1", monthly_budget_minor=5000),
        required_capabilities=("file_storage", "nosql_data", "jobs"),
        organization_id="org", environment_id=None,
    )


@pytest.mark.parametrize("memory,timeout", [(128, 1), (256, 30), (512, 60), (1024, 120), (256, 120)])
def test_blueprint_compiles_complete_graph_with_scoped_access(memory, timeout):
    selection = BlueprintSelection(
        blueprint="serverless-api-data-async-v1", memory_mb=memory,
        timeout_seconds=timeout, rationale="Small HTTP service with storage and queued work.",
    )
    result = compile_blueprint(selection, context())
    assert result == compile_blueprint(selection, context())
    assert result.requirements.monthly_budget_minor == 5000
    assert selection.rationale in result.assumptions
    resources = {r.resource_id: r for r in result.resources}
    assert set(resources) == {
        "uploads", "uploads-block", "uploads-encryption", "uploads-owner", "uploads-transport", "uploads-versioning",
        "records", "dead-letter", "queue",
        "runtime-logs", "runtime-role", "runtime-policy", "api-function", "queue-consumer", "http-api",
        "integration", "route", "stage", "api-permission",
    }
    function = resources["api-function"]
    assert function.arguments["memory_size"] == memory
    assert function.arguments["timeout"] == timeout
    assert function.arguments["source_code_hash"] == base64.b64encode(bytes.fromhex("b" * 64)).decode()
    assert function.arguments["role"] == {
        "kind": "resource_reference", "resource_id": "runtime-role",
        "output_name": "arn", "value_type": "aws_arn",
    }
    # A literal name plus depends_on: function_name is a provider input, and the
    # ownership check binds the untaggable permission to its planned function.
    assert resources["api-permission"].arguments["function_name"] == (
        resources["api-function"].arguments["function_name"]
    )
    assert "api-function" in resources["api-permission"].depends_on
    assert "function_name" not in {item.name for item in resources["api-function"].outputs}
    assert resources["route"].arguments["authorization_type"] == "AWS_IAM"
    assert resources["queue"].arguments["visibility_timeout_seconds"] == timeout * 6
    policy = json.loads(resources["runtime-policy"].arguments["policy"])
    assert all("NotAction" not in item and "NotResource" not in item for item in policy["Statement"])
    assert all("*" not in action for item in policy["Statement"] for action in item["Action"])
    transport = json.loads(resources["uploads-transport"].arguments["policy"])["Statement"][0]
    assert transport["Effect"] == "Deny"
    assert transport["Condition"]["Bool"]["aws:SecureTransport"] == "false"
    assert resources["uploads-versioning"].arguments["versioning_configuration"][0]["status"] == "Enabled"
    rendered = terraform_resource_blocks(result, expected_account_id=context().account_id, region=context().region)
    assert rendered["aws_lambda_permission"]["api_permission"]["source_arn"] == (
        "${aws_apigatewayv2_api.http_api.execution_arn}/*/*"
    )
    assert rendered["aws_lambda_function"]["api_function"]["role"] == (
        "${aws_iam_role.runtime_role.arn}"
    )
    assert rendered["aws_lambda_permission"]["api_permission"]["function_name"] == (
        rendered["aws_lambda_function"]["api_function"]["function_name"]
    )
    assert rendered["aws_iam_role_policy"]["runtime_policy"]["role"] == (
        resources["runtime-role"].arguments["name"]
    )
    assert "aws_iam_role.runtime_role" in rendered["aws_iam_role_policy"]["runtime_policy"]["depends_on"]
    assert build_nova_plan_access_policy(result, account_id=context().account_id, region=context().region)


def test_blueprint_selection_forbids_model_authored_resources_or_iam():
    with pytest.raises(ValidationError):
        BlueprintSelection.model_validate({
            "blueprint": "serverless-api-data-async-v1", "rationale": "x",
            "resources": [{"resource_type": "aws_iam_role"}],
        })
    with pytest.raises(ValidationError):
        BlueprintSelection.model_validate({
            "blueprint": "other", "rationale": "x", "memory_mb": 256,
        })


def test_blueprint_project_and_artifact_bindings_are_not_interchangeable():
    selection = BlueprintSelection(blueprint="serverless-api-data-async-v1", rationale="x")
    first = compile_blueprint(selection, context("project-one"))
    other = compile_blueprint(selection, context("project-two"))
    assert first != other
    for changed in (replace(context(), organization_id="other-org"),
                    replace(context(), environment_id="staging")):
        alternate = compile_blueprint(selection, changed)
        first_bucket = next(r.arguments["bucket"] for r in first.resources if r.resource_id == "uploads")
        alternate_bucket = next(r.arguments["bucket"] for r in alternate.resources if r.resource_id == "uploads")
        assert first_bucket != alternate_bucket
    with pytest.raises(ValueError):
        compile_blueprint(selection, BlueprintContext(
            account_id="123456789012", region="us-east-1", project_id="project-one",
            revision_id="revision-1", context_sha256="a" * 64, artifact_sha256="invalid",
            requirements=WorkloadRequirements(region="us-east-1"),
            required_capabilities=("file_storage", "nosql_data", "jobs"),
            organization_id="org", environment_id=None,
        ))


def test_blueprint_rejects_unsupported_workloads():
    selection = BlueprintSelection(blueprint="serverless-api-data-async-v1", rationale="x")
    original = context()
    unsupported = BlueprintContext(
        account_id=original.account_id, region=original.region, project_id=original.project_id,
        revision_id=original.revision_id, context_sha256=original.context_sha256,
        artifact_sha256=original.artifact_sha256, requirements=original.requirements,
        required_capabilities=("file_storage", "relational_data", "jobs", "kubernetes"),
        organization_id="org", environment_id=None,
    )
    with pytest.raises(ValueError, match="not supported"):
        compile_blueprint(selection, unsupported)


def test_original_customer_recovery_requirement_is_not_silently_discarded():
    selection = BlueprintSelection(blueprint="serverless-api-postgres-async-v1", rationale="x")
    original_request = replace(context(), required_capabilities=(
        "backup_recovery", "file_storage", "jobs", "relational_data",
    ))
    with pytest.raises(ValueError, match="explicit typed RPO and RTO"):
        compile_blueprint(selection, original_request)
    recovery_target = RecoveryRequirement(
        backup_required=True,
        recovery_point_objective_minutes=60,
        recovery_time_objective_minutes=240,
    )
    accepted = replace(original_request, recovery=recovery_target)
    proposal = compile_blueprint(selection, accepted)
    assert proposal.recovery == recovery_target
    assert any("restore exercise" in item for item in proposal.limitations)


def test_postgres_blueprint_preserves_relational_secret_and_network_bindings():
    from davdeploy.generated_deployment_contract import terraform_resource_blocks

    selection = BlueprintSelection(blueprint="serverless-api-postgres-async-v1", rationale="Relational workload.")
    postgres = replace(context(), required_capabilities=("file_storage", "relational_data", "jobs"))
    proposal = compile_blueprint(selection, postgres)
    resources = {resource.resource_id: resource for resource in proposal.resources}
    assert resources["records"].resource_type == "aws_rds_cluster"
    assert resources["records"].arguments["manage_master_user_password"] is True
    assert resources["records"].arguments["enable_http_endpoint"] is True
    assert resources["database-writer"].arguments["publicly_accessible"] is False
    assert resources["database-security"].arguments["ingress"] == []
    # Each revision's teardown keeps its own final snapshot.
    snapshot = resources["records"].arguments["final_snapshot_identifier"]
    later = compile_blueprint(selection, replace(postgres, revision_id=f"{postgres.revision_id}-later"))
    later_snapshot = next(r for r in later.resources if r.resource_id == "records").arguments["final_snapshot_identifier"]
    assert snapshot.startswith(resources["records"].arguments["cluster_identifier"].removesuffix("-database") + "-final-")
    assert snapshot != later_snapshot

    # Redeploying one revision after a teardown kept its snapshot must not reuse that name.
    def snapshot_of(run_id):
        compiled = compile_blueprint(selection, replace(postgres, plan_run_id=run_id))
        return next(r for r in compiled.resources if r.resource_id == "records").arguments["final_snapshot_identifier"]

    assert snapshot_of("plan-run-a") == snapshot_of("plan-run-a")
    assert snapshot_of("plan-run-a") != snapshot_of("plan-run-b") != snapshot
    variables = resources["api-function"].arguments["environment"][0]["variables"]
    assert variables["DATABASE_SECRET_ARN"]["resource_id"] == "records"
    compiled = terraform_resource_blocks(proposal, expected_account_id=postgres.account_id, region=postgres.region)
    assert "secretsmanager:GetSecretValue" in compiled["aws_iam_role_policy"]["database_secret_access"]["policy"]
    policy = build_nova_plan_access_policy(proposal, account_id=postgres.account_id, region=postgres.region)
    statements = policy.document["Statement"]
    scope = next(item for item in statements if "NotResource" in item)
    assert "Condition" not in scope
    # The blueprint's SQS mapping keeps its get of a deleted mapping exempt.
    assert scope["NotAction"] == ["ec2:*", "sts:*", "lambda:GetEventSourceMapping", "rds:DescribeGlobalClusters"]
    assert "s3:GetBucketPolicy" not in scope["NotAction"]
    assert "arn:aws:s3:::unrelated-bucket" not in scope["NotResource"]
    assert any(item.get("Action") == "ec2:*" and item.get("Condition") == {
        "StringNotEquals": {"ec2:Region": "us-east-1"}} for item in statements)
    assert len(json.dumps(policy.document, separators=(",", ":"))) <= 2048
    with pytest.raises(ValueError, match="required database"):
        compile_blueprint(selection, context())


@pytest.mark.parametrize("region", ["cn-north-1", "us-gov-west-1", "us-iso-east-1", "eu-iso-west-1"])
def test_blueprint_rejects_other_aws_partitions(region):
    selection = BlueprintSelection(blueprint="serverless-api-data-async-v1", rationale="x")
    with pytest.raises(ValueError, match="region"):
        compile_blueprint(selection, replace(context(), region=region))


def test_model_selection_only_supplies_bounded_blueprint_parameters():
    from dataclasses import replace

    from davdeploy.contracts import ModelResponse, TenantScope
    from davdeploy.nova_blueprint_selection import select_blueprint
    from davdeploy.terraform_generation import generation_context_digest

    plan = {"target": {"account_id": "123456789012", "region": "us-east-1"},
            "architecture": {"required_capabilities": ["file_storage", "nosql_data", "jobs"]}}
    bound = replace(context(), context_sha256=generation_context_digest(plan, "revision-1"))

    class Gateway:
        def generate_structured(self, request, document, output_schema):
            assert document["approved_plan"] == plan
            assert "resources" not in output_schema["properties"]
            return ModelResponse(request=request, output={
                "blueprint": "serverless-api-data-async-v1", "memory_mb": 512,
                "timeout_seconds": 30, "rationale": "Supported workload.",
            })

    result = select_blueprint(
        gateway=Gateway(), model_id="nova-test", approved_plan=plan,
        tenant=TenantScope(organization_id="org", workspace_id="org", project_id="project-one", actor_id="actor"), context=bound,
    )
    assert result.proposal.context_digest == bound.context_sha256
    assert next(r for r in result.proposal.resources if r.resource_id == "api-function").arguments["memory_size"] == 512


def test_model_selection_rejects_injected_resources_and_stale_context():
    from dataclasses import replace

    from davdeploy.contracts import ModelResponse, TenantScope
    from davdeploy.nova_blueprint_selection import select_blueprint
    from davdeploy.terraform_generation import (
        NovaTerraformGenerationFailed,
        generation_context_digest,
    )

    plan = {"target": {"account_id": "123456789012", "region": "us-east-1"},
            "architecture": {"required_capabilities": ["file_storage", "nosql_data", "jobs"]}}
    bound = replace(context(), context_sha256=generation_context_digest(plan, "revision-1"))

    class Gateway:
        def generate_structured(self, request, document, output_schema):
            return ModelResponse(request=request, output={
                "blueprint": "serverless-api-data-async-v1", "memory_mb": 256,
                "timeout_seconds": 30, "rationale": "x", "resources": [],
            })

    kwargs = {"gateway": Gateway(), "model_id": "nova-test", "approved_plan": plan,
              "tenant": TenantScope(organization_id="org", workspace_id="org", project_id="project-one", actor_id="actor")}
    with pytest.raises(NovaTerraformGenerationFailed, match="bounded schema"):
        select_blueprint(**kwargs, context=bound)
    with pytest.raises(ValueError, match="source revision"):
        select_blueprint(**kwargs, context=context())
    with pytest.raises(ValueError, match="tenant scope"):
        select_blueprint(**kwargs, context=replace(bound, project_id="another-project"))


def test_model_selection_rejects_response_from_a_different_request():
    from dataclasses import replace

    from davdeploy.contracts import ModelResponse, TenantScope
    from davdeploy.model_gateway import ModelGatewayUnavailable
    from davdeploy.nova_blueprint_selection import select_blueprint
    from davdeploy.terraform_generation import generation_context_digest

    plan = {"target": {"account_id": "123456789012", "region": "us-east-1"},
            "architecture": {"required_capabilities": ["file_storage", "nosql_data", "jobs"]}}
    bound = replace(context(), context_sha256=generation_context_digest(plan, "revision-1"))

    class Gateway:
        def generate_structured(self, request, document, output_schema):
            return ModelResponse(request=request.model_copy(update={"request_id": "different"}), output={})

    with pytest.raises(ModelGatewayUnavailable, match="bound"):
        select_blueprint(
            gateway=Gateway(), model_id="nova-test", approved_plan=plan, context=bound,
            tenant=TenantScope(organization_id="org", workspace_id="org", project_id="project-one", actor_id="actor"),
        )


def test_unknown_api_source_requires_exact_owned_api_expression():
    from copy import deepcopy

    from davdeploy.generated_plan_policy import _check_policy_critical_unknowns

    proposal = compile_blueprint(
        BlueprintSelection(blueprint="serverless-api-data-async-v1", rationale="x"), context()
    )
    blocks = terraform_resource_blocks(proposal, expected_account_id=context().account_id, region=context().region)
    configuration = {"resource": blocks}
    permission = blocks["aws_lambda_permission"]["api_permission"]
    api = "aws_apigatewayv2_api.http_api"
    address = "aws_lambda_permission.api_permission"
    function_name = next(
        resource.arguments["function_name"]
        for resource in proposal.resources
        if resource.resource_id == "api-function"
    )
    document = {
        "resource_changes": [{"address": address, "type": "aws_lambda_permission", "change": {
            "after_unknown": {"source_arn": True},
            "after": {
                "principal": permission["principal"],
                "action": permission["action"],
                "function_name": function_name,
            },
        }}],
        "configuration": {"root_module": {"resources": [
            {"address": api, "expressions": {}},
            {"address": address, "expressions": {"source_arn": {"references": [api, api + ".execution_arn"]}}},
        ]}},
    }
    findings = []
    _check_policy_critical_unknowns(document, findings, proposal, configuration)
    assert not findings
    wrong = deepcopy(configuration)
    wrong["resource"]["aws_lambda_permission"]["api_permission"]["source_arn"] = "*"
    findings = []
    _check_policy_critical_unknowns(document, findings, proposal, wrong)
    assert {finding.code for finding in findings} == {"policy_critical_value_unknown"}
    findings = []
    _check_policy_critical_unknowns(document, findings, proposal)
    assert {finding.code for finding in findings} == {"policy_critical_value_unknown"}
    wrong_document = deepcopy(document)
    wrong_document["configuration"]["root_module"]["resources"][1]["expressions"]["source_arn"]["references"] = ["aws_apigatewayv2_api.other.execution_arn"]
    findings = []
    _check_policy_critical_unknowns(wrong_document, findings, proposal, configuration)
    assert {finding.code for finding in findings} == {"policy_critical_value_unknown"}
    document["resource_changes"][0]["change"]["after_unknown"]["principal"] = True
    findings = []
    _check_policy_critical_unknowns(document, findings, proposal, configuration)
    assert {finding.code for finding in findings} == {"policy_critical_value_unknown"}


@pytest.mark.parametrize(
    "capabilities,expected",
    [
        (["file_storage", "nosql_data", "jobs"], "serverless-api-data-async-v1"),
        (["file_storage", "relational_data", "jobs"], "serverless-api-postgres-async-v1"),
    ],
)
def test_model_is_offered_only_the_blueprint_for_the_required_database(capabilities, expected):
    """Hosted run 68809ec9 picked PostgreSQL for a DynamoDB workload; the database is not the model's choice."""
    from dataclasses import replace

    from davdeploy.contracts import ModelResponse, TenantScope
    from davdeploy.nova_blueprint_selection import select_blueprint
    from davdeploy.terraform_generation import (
        NovaTerraformGenerationFailed,
        generation_context_digest,
    )

    plan = {"target": {"account_id": "123456789012", "region": "us-east-1"},
            "architecture": {"required_capabilities": capabilities}}
    bound = replace(context(), required_capabilities=tuple(capabilities),
                    context_sha256=generation_context_digest(plan, "revision-1"))
    wrong = next(b for b in ("serverless-api-data-async-v1", "serverless-api-postgres-async-v1") if b != expected)
    offered = {}

    def gateway(choice):
        class Gateway:
            def generate_structured(self, request, document, output_schema):
                offered["enum"] = output_schema["properties"]["blueprint"]["enum"]
                offered["document"] = document["offered_blueprint"]
                offered["task"] = document["task"]
                return ModelResponse(request=request, output={
                    "blueprint": choice, "memory_mb": 256, "timeout_seconds": 30, "rationale": "x",
                })
        return Gateway()

    tenant = TenantScope(organization_id="org", workspace_id="org", project_id="project-one", actor_id="actor")
    with pytest.raises(NovaTerraformGenerationFailed, match="did not request"):
        select_blueprint(gateway=gateway(wrong), model_id="nova-test", approved_plan=plan,
                         tenant=tenant, context=bound)
    task = offered.pop("task")
    assert offered == {"enum": [expected, "unsupported"], "document": expected}
    # Hosted Nova chose a 300-second timeout when the plan carried 300 ms usage durations.
    assert "a whole number from 1 to 120" in task and "128, 256, 512 or 1024" in task


def test_long_rationale_is_shortened_but_other_fields_stay_strict():
    """Hosted Nova wrote 600+ character rationales for a correct selection."""
    from dataclasses import replace

    from davdeploy.contracts import ModelResponse, TenantScope
    from davdeploy.nova_blueprint_selection import select_blueprint
    from davdeploy.terraform_generation import (
        NovaTerraformGenerationFailed,
        generation_context_digest,
    )

    plan = {"target": {"account_id": "123456789012", "region": "us-east-1"},
            "architecture": {"required_capabilities": ["file_storage", "nosql_data", "jobs"]}}
    bound = replace(context(), context_sha256=generation_context_digest(plan, "revision-1"))

    def gateway(output):
        class Gateway:
            def generate_structured(self, request, document, output_schema):
                return ModelResponse(request=request, output=output)
        return Gateway()

    tenant = TenantScope(organization_id="org", workspace_id="org", project_id="project-one", actor_id="actor")
    long_note = "word " * 200
    result = select_blueprint(
        gateway=gateway({"blueprint": "serverless-api-data-async-v1", "memory_mb": 256,
                         "timeout_seconds": 30, "rationale": long_note}),
        model_id="nova-test", approved_plan=plan, tenant=tenant, context=bound,
    )
    assert any(len(item) <= 500 and item.endswith("...") for item in result.proposal.assumptions)
    with pytest.raises(NovaTerraformGenerationFailed, match="bounded schema"):
        select_blueprint(
            gateway=gateway({"blueprint": "serverless-api-data-async-v1", "memory_mb": 300,
                             "timeout_seconds": 30, "rationale": long_note}),
            model_id="nova-test", approved_plan=plan, tenant=tenant, context=bound,
        )


def test_literal_permission_function_binding_requires_exact_planned_dependency():
    from davdeploy.generated_plan_policy import _owned_api_permission_function_binding

    proposal = compile_blueprint(
        BlueprintSelection(blueprint="serverless-api-data-async-v1", rationale="x"), context()
    )
    permission = next(r for r in proposal.resources if r.resource_id == "api-permission")
    function = next(r for r in proposal.resources if r.resource_id == "api-function")
    name = function.arguments["function_name"]
    assert _owned_api_permission_function_binding(permission, proposal) == (function.name, name, name)
    other_name = permission.model_copy(
        update={"arguments": {**permission.arguments, "function_name": "someone-elses-function"}}
    )
    assert _owned_api_permission_function_binding(other_name, proposal) is None
    no_dependency = permission.model_copy(update={"depends_on": ()})
    assert _owned_api_permission_function_binding(no_dependency, proposal) is None


def test_a_postgres_service_can_have_a_dynamodb_table_beside_its_database():
    from davdeploy.nova_apply_access import (
        BlueprintApplyScope,
        blueprint_apply_access_policy,
        blueprint_simulation_targets,
        proposal_blueprint_flags,
    )

    selection = BlueprintSelection(blueprint="serverless-api-postgres-async-v1", rationale="Both databases.")
    both = replace(context(), required_capabilities=("file_storage", "relational_data", "nosql_data", "jobs"))
    proposal = compile_blueprint(selection, both)
    resources = {resource.resource_id: resource for resource in proposal.resources}
    assert resources["records"].resource_type == "aws_rds_cluster"
    assert resources["items"].resource_type == "aws_dynamodb_table"
    assert resources["items"].arguments["deletion_protection_enabled"] is True
    function = resources["api-function"]
    variables = function.arguments["environment"][0]["variables"]
    assert variables["DATABASE_SECRET_ARN"]["resource_id"] == "records"
    assert variables["DYNAMODB_TABLE_NAME"].endswith("-table")
    assert "items" in function.depends_on
    runtime = json.loads(resources["runtime-policy"].arguments["policy"])
    actions = {action for statement in runtime["Statement"] for action in statement["Action"]}
    assert {"rds-data:ExecuteStatement", "dynamodb:PutItem"} <= actions
    assert {item.target_resource_id for item in proposal.health_assertions if item.kind == "database_roundtrip"} == {
        "records", "items"}
    plan_policy = build_nova_plan_access_policy(proposal, account_id=both.account_id, region=both.region)
    assert len(json.dumps(plan_policy.document, separators=(",", ":"))) <= 2048

    # Deploying it: the trusted proposal says the table is expected, and the session fits STS.
    flags = proposal_blueprint_flags({item.resource_type for item in proposal.resources})
    assert flags["relational"] and flags["relational_table"]
    scope = BlueprintApplyScope(name_suffix="c" * 20, project_tag="sha256:" + "d" * 64,
                                relational=True, relational_table=True)
    policy = blueprint_apply_access_policy(account_id="654654474502", region="eu-west-1", scope=scope)
    encoded = json.dumps(policy.document, sort_keys=True, separators=(",", ":"))
    assert len(encoded) <= 2048
    services = policy.document["Statement"][0]
    assert {"dynamodb:*", "rds:*"} <= set(services["Action"])
    # The permission check still probes each service on its own ARN.
    role = "arn:aws:iam::654654474502:role/davdeployNovaApply-3964addb-9f00-4c87-b829-2c3cd3b0b48c"
    probed = {target for target, _, _ in blueprint_simulation_targets(services, role_arn=role)}
    prefix = "davdeploy-" + "c" * 20
    assert any(target.startswith(f"arn:aws:dynamodb:eu-west-1:654654474502:table/{prefix}-") for target in probed)
    assert any(target.startswith(f"arn:aws:rds:eu-west-1:654654474502:cluster:{prefix}-") for target in probed)
    assert any(target.startswith(f"arn:aws:sqs:eu-west-1:654654474502:{prefix}-") for target in probed)
    with pytest.raises(ValueError):
        BlueprintApplyScope(name_suffix="c" * 20, project_tag="sha256:" + "d" * 64, relational_table=True)


@pytest.mark.parametrize("blueprint,capabilities", [
    ("serverless-api-data-async-v1", ("file_storage", "nosql_data", "jobs")),
    ("serverless-api-postgres-async-v1", ("file_storage", "relational_data", "nosql_data", "jobs")),
])
def test_default_dynamodb_bounds_cover_exactly_the_planned_tables(blueprint, capabilities):
    """Pricing refuses bounds that miss a planned table; the default must name the one the blueprint makes."""
    from davdeploy.generated_plan_serverless_defaults import (
        SERVERLESS_PROFILE,
        serverless_usage_or_defaults,
    )

    proposal = compile_blueprint(BlueprintSelection(blueprint=blueprint, rationale="Tables."),
                                 replace(context(), required_capabilities=capabilities))
    tables = {f"aws_dynamodb_table.{resource.resource_id.replace('-', '_')}" for resource in proposal.resources
              if resource.resource_type == "aws_dynamodb_table"}
    revision = {"summary": {"selected_profile": SERVERLESS_PROFILE},
                "architecture": {"required_capabilities": list(capabilities)}}
    *_, dynamodb = serverless_usage_or_defaults(revision, s3=None, sqs=None, rds=None, serverless=None, dynamodb=None)
    assert set(dynamodb["tables"]) == tables
