"""The saved-plan gate that refuses applies which would overflow AWS size limits (#1015)."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "check_aws_size_limits", ROOT / "scripts/check_aws_size_limits.py"
)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


def _inline(address: str, role: str, size: int) -> dict:
    padding = "x" * max(size - 60, 1)
    policy = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [{"Effect": "Allow", "Action": "s3:GetObject", "Resource": padding}],
        }
    )
    return {
        "address": address,
        "type": "aws_iam_role_policy",
        "change": {
            "actions": ["update"],
            "after": {"role": role, "policy": policy},
            "after_unknown": {},
        },
    }


def _lambda(address: str, variables: dict) -> dict:
    return {
        "address": address,
        "type": "aws_lambda_function",
        "change": {
            "actions": ["update"],
            "after": {"environment": [{"variables": variables}]},
            "after_unknown": {},
        },
    }


def test_inline_policies_near_the_aggregate_limit_are_refused():
    plan = {
        "resource_changes": [
            _inline("a", "davdeploy-api", 5_000),
            _inline("b", "davdeploy-api", 4_500),
        ]
    }
    problems = checker.check(plan)
    assert problems and "davdeploy-api" in problems[0] and "managed policy" in problems[0]


def test_policies_on_different_roles_are_counted_separately_and_deleted_ones_not_at_all():
    deleted = _inline("gone", "davdeploy-api", 9_000)
    deleted["change"]["actions"] = ["delete"]
    plan = {
        "resource_changes": [
            _inline("a", "davdeploy-api", 5_000),
            _inline("b", "davdeploy-worker", 5_000),
            deleted,
        ]
    }
    assert checker.check(plan) == []


def test_an_oversized_lambda_environment_is_refused_and_a_small_one_passes():
    assert checker.check(
        {"resource_changes": [_lambda("aws_lambda_function.api", {"A": "x" * 4_100})]}
    )
    assert (
        checker.check({"resource_changes": [_lambda("aws_lambda_function.api", {"A": "x" * 100})]})
        == []
    )


def test_problems_name_addresses_and_sizes_but_never_policy_text():
    plan = {"resource_changes": [_inline("a", "davdeploy-api", 9_500)]}
    assert all("s3:GetObject" not in problem for problem in checker.check(plan))


def test_the_plan_workflow_runs_the_gate_before_saving_the_plan():
    workflow = (ROOT / ".github/workflows/terraform-plan.yml").read_text()
    assert workflow.index("check_aws_size_limits.py") < workflow.index(
        'put-object --bucket "${TF_PLAN_BUCKET}"'
    )


def test_the_lambda_environment_holds_only_what_precedes_the_runtime_config():
    main = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    start = main.index("  runtime_environment = {")
    block = main[start : main.index("  }", start)]
    keys = {line.split("=")[0].strip() for line in block.splitlines()[1:] if "=" in line}
    assert keys == {
        "DAVDEPLOY_HOSTED_MODE",
        "DAVDEPLOY_RUNTIME_CONFIG_PARAMETER",
        "DAVDEPLOY_RUNTIME_CONFIG_SHA256",
        "ALLOW_CLOUD_PLAN",
        "ALLOW_CLOUD_APPLY",
    }
