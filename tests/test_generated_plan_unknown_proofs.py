"""Proofs that let a Nova plan carry values Terraform cannot know until apply."""

from __future__ import annotations

import copy

import pytest
from davdeploy import generated_plan_policy as policy
from davdeploy.generated_deployment_contract import WorkloadRequirements
from davdeploy.nova_blueprints import BlueprintContext, BlueprintSelection, compile_blueprint


def proposal():
    context = BlueprintContext(
        account_id="123456789012", region="us-east-1", project_id="project-one",
        revision_id="revision-1", context_sha256="a" * 64, artifact_sha256="b" * 64,
        requirements=WorkloadRequirements(region="us-east-1", monthly_budget_minor=5000),
        required_capabilities=("file_storage", "nosql_data", "jobs"),
        organization_id="org", environment_id=None,
    )
    selection = BlueprintSelection(
        blueprint="serverless-api-data-async-v1", memory_mb=256, timeout_seconds=30,
        rationale="Small HTTP service with storage and queued work.",
    )
    return compile_blueprint(selection, context)


def addresses(value):
    by_id = {item.resource_id: item for item in value.resources}
    function = by_id["api-function"]
    role = by_id[function.arguments["role"]["resource_id"]]
    return f"aws_lambda_function.{function.name}", f"aws_iam_role.{role.name}"


def role_plan(function_address, role_address, *, role_action="create"):
    return {
        "resource_changes": [
            {"address": role_address, "type": "aws_iam_role",
             "change": {"actions": [role_action], "after_unknown": {"arn": True}}},
            {"address": function_address, "type": "aws_lambda_function",
             "change": {"actions": ["create"], "after_unknown": {"role": True, "arn": True}}},
        ],
        "configuration": {"root_module": {"resources": [
            {"address": function_address, "expressions": {"role": {
                "references": [f"{role_address}.arn", role_address]}}},
        ]}},
    }


def test_unknown_role_is_proven_when_its_named_role_is_created_in_the_plan():
    value = proposal()
    function_address, role_address = addresses(value)
    proven = policy._planned_role_lambda_unknown_paths(value, role_plan(function_address, role_address))
    assert proven == {function_address: frozenset({("role",)})}


@pytest.mark.parametrize("mutation", ["role_not_created", "other_role_referenced", "role_known"])
def test_unknown_role_proof_fails_closed(mutation):
    value = proposal()
    function_address, role_address = addresses(value)
    document = role_plan(
        function_address, role_address,
        role_action="update" if mutation == "role_not_created" else "create",
    )
    function_config = document["configuration"]["root_module"]["resources"][0]
    if mutation == "other_role_referenced":
        function_config["expressions"]["role"]["references"] = ["aws_iam_role.other.arn", "aws_iam_role.other"]
    if mutation == "role_known":
        document["resource_changes"][1]["change"]["after_unknown"] = {"arn": True}
    assert policy._planned_role_lambda_unknown_paths(value, document) == {}


def queue_plan(*, actions=("create",), configured=None, extra_type=None):
    change = {"actions": list(actions), "after_unknown": {"redrive_policy": True, "arn": True}}
    document = {
        "resource_changes": [{"address": "aws_sqs_queue.dlq", "type": "aws_sqs_queue", "change": change}],
        "configuration": {"root_module": {"resources": [
            {"address": "aws_sqs_queue.dlq", "expressions": configured or {"name": {"constant_value": "q"}}},
        ]}},
    }
    if extra_type:
        document["resource_changes"].append({"address": f"{extra_type}.x", "type": extra_type, "change": {}})
    return change, document


def test_unset_redrive_policy_on_a_new_queue_is_allowed():
    change, document = queue_plan()
    assert policy._unconfigured_sqs_redrive_unknown_paths("aws_sqs_queue.dlq", change, document) == frozenset(
        {("redrive_policy",)}
    )


@pytest.mark.parametrize("case", ["update", "configured", "standalone_redrive"])
def test_unset_redrive_allowance_fails_closed(case):
    change, document = queue_plan(
        actions=("update",) if case == "update" else ("create",),
        configured={"redrive_policy": {"references": ["aws_sqs_queue.other.arn"]}} if case == "configured" else None,
        extra_type="aws_sqs_queue_redrive_policy" if case == "standalone_redrive" else None,
    )
    assert policy._unconfigured_sqs_redrive_unknown_paths("aws_sqs_queue.dlq", change, document) == frozenset()


def test_route_accepts_terraforms_full_reference_traversal():
    assert policy._expected_reference_traversal("aws_apigatewayv2_api.http_api", "id") == {
        "aws_apigatewayv2_api.http_api", "aws_apigatewayv2_api.http_api.id"
    }


def test_false_unknown_markers_are_valid_only_inside_lists():
    assert policy._valid_unknown_tree({"architectures": [False], "tags": {"a": True}})
    assert not policy._valid_unknown_tree({"block_public_acls": False})
    assert not policy._valid_unknown_tree(copy.deepcopy({"nested": {"flag": False}}))
