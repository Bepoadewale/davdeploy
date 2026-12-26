from __future__ import annotations

import json
from dataclasses import replace
from fnmatch import fnmatchcase

import pytest
from davdeploy.generated_plan_policy import _check_iam_permissions
from davdeploy.nova_apply_access import build_nova_workload_boundary_policy
from davdeploy.nova_blueprints import BlueprintSelection, compile_blueprint
from davdeploy.nova_model_access import (
    MODEL_CATALOGUE,
    ModelAccessError,
    model_access_of,
    model_resources,
    normalize_model_id,
)
from davdeploy.service import ProductService

from tests.test_nova_blueprints import context

SELECTION = BlueprintSelection(blueprint="serverless-api-data-async-v1", memory_mb=256, timeout_seconds=30,
                               rationale="Small HTTP service with storage, queued work and a model.")
MODEL = "us.amazon.nova-2-lite-v1:0"


def _compiled(model):
    result = compile_blueprint(SELECTION, replace(context(), model_access=model))
    resources = {r.resource_id: r for r in result.resources}
    policy = json.loads(resources["runtime-policy"].arguments["policy"])
    variables = resources["api-function"].arguments["environment"][0]["variables"]
    return result, policy, variables


def test_the_function_may_invoke_exactly_the_chosen_model():
    result, policy, variables = _compiled(MODEL)
    grants = [item for item in policy["Statement"] if item["Action"][0].startswith("bedrock:")]
    assert grants == [{"Effect": "Allow", "Action": ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
                       "Resource": [
                           f"arn:aws:bedrock:us-east-1:123456789012:inference-profile/{MODEL}",
                           "arn:aws:bedrock:us-east-1::foundation-model/amazon.nova-2-lite-v1:0",
                           "arn:aws:bedrock:us-east-2::foundation-model/amazon.nova-2-lite-v1:0",
                           "arn:aws:bedrock:us-west-2::foundation-model/amazon.nova-2-lite-v1:0",
                       ]}]
    assert variables["BEDROCK_MODEL_ID"] == MODEL
    assert any("billed per token" in item for item in result.limitations)


def test_without_model_access_nothing_changes():
    _, policy, variables = _compiled(None)
    assert not [item for item in policy["Statement"] if item["Action"][0].startswith("bedrock:")]
    assert "BEDROCK_MODEL_ID" not in variables


def test_the_grant_passes_the_plan_policy_and_stays_inside_the_workload_boundary():
    _, policy, _ = _compiled(MODEL)
    findings: list = []
    _check_iam_permissions(policy, "aws_iam_role_policy.runtime_policy", "123456789012", findings)
    assert [item for item in findings if getattr(item, "decision", "") == "DENY"] == []
    boundary = build_nova_workload_boundary_policy("123456789012")["Statement"]
    for model in MODEL_CATALOGUE:
        for resource in model_resources("123456789012", "us-east-1", model):
            assert any(
                "bedrock:InvokeModel" in item["Action"]
                and any(fnmatchcase(resource, pattern) for pattern in _list(item["Resource"]))
                for item in boundary
            ), resource


def _list(value):
    return value if isinstance(value, list) else [value]


@pytest.mark.parametrize("value", ["anthropic.claude-3-haiku", "us.anthropic.claude-haiku-4-5-20251001-v1:0",
                                   "amazon.nova-lite-v1:0", "", None, 7])
def test_only_catalogued_models_are_accepted(value):
    with pytest.raises(ModelAccessError):
        normalize_model_id(value)


def test_model_access_needs_a_us_region():
    with pytest.raises(ModelAccessError):
        model_resources("123456789012", "eu-west-1", MODEL)
    with pytest.raises(ModelAccessError):
        compile_blueprint(SELECTION, replace(context(), model_access="amazon.titan-text-express-v1"))


def test_the_constraint_sets_and_removes_the_model_for_serverless_plans_only():
    content = {"summary": {"selected_profile": "aws-lambda-api"}}
    target: dict = {}
    constraints: dict = {}
    ProductService._apply_model_access_constraint({"model_access": f" {MODEL} "}, content, target, constraints)
    assert target == {"model_access": MODEL} == constraints
    assert model_access_of({"target": target}) == MODEL
    ProductService._apply_model_access_constraint({"model_access": ""}, content, target, constraints)
    assert target == {} == constraints
    with pytest.raises(ValueError, match="serverless API plans only"):
        ProductService._apply_model_access_constraint(
            {"model_access": MODEL}, {"summary": {"selected_profile": "aws-ecs-fargate"}}, {}, {})
