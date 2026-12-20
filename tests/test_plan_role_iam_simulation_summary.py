from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/summarize_plan_role_iam_simulation.py"
SPEC = importlib.util.spec_from_file_location("plan_role_iam_simulation_summary", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
plan_role_iam_simulation_summary = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plan_role_iam_simulation_summary)
summarize_simulation = plan_role_iam_simulation_summary.summarize_simulation
classify_simulation_error = plan_role_iam_simulation_summary.classify_simulation_error

ACCOUNT_ID = "654654474502"
REGION = "us-east-1"


def test_simulation_summarizes_only_expected_actions_and_function_labels():
    response = {
        "EvaluationResults": [
            {
                "EvalActionName": "lambda:GetFunction",
                "EvalDecisionDetails": {
                    "OrganizationsDecisionDetail": {"AllowedByOrganizations": True},
                    "PermissionsBoundaryDecisionDetail": {"AllowedByPermissionsBoundary": True},
                },
                "ResourceSpecificResults": [
                    {
                        "EvalResourceName": (
                            f"arn:aws:lambda:{REGION}:{ACCOUNT_ID}:function:davdeploy-api"
                        ),
                        "EvalResourceDecision": "allowed",
                        "MatchedStatements": [
                            {
                                "SourcePolicyId": "private-policy-name",
                                "SourcePolicyType": "IAM Policy",
                            }
                        ],
                        "MissingContextValues": [],
                    }
                ],
            }
        ]
    }
    lines = summarize_simulation(response, ACCOUNT_ID, REGION)

    assert lines == ["iam_simulation_status=incomplete"]


def test_simulation_maps_complete_results_to_safe_labels_only():
    evaluations = []
    for action in (
        "lambda:GetFunction",
        "lambda:GetFunctionConfiguration",
    ):
        evaluations.append(
            {
                "EvalActionName": action,
                "EvalDecisionDetails": {
                    "OrganizationsDecisionDetail": {"AllowedByOrganizations": False},
                    "PermissionsBoundaryDecisionDetail": {"AllowedByPermissionsBoundary": True},
                },
                "ResourceSpecificResults": [
                    {
                        "EvalResourceName": (
                            f"arn:aws:lambda:{REGION}:{ACCOUNT_ID}:function:{function}"
                        ),
                        "EvalResourceDecision": "allowed",
                        "MatchedStatements": [
                            {
                                "SourcePolicyId": "private-policy-name",
                                "SourcePolicyType": "IAM Policy",
                            }
                        ],
                        "MissingContextValues": [],
                    }
                    for function in (
                        "davdeploy-api",
                        "davdeploy-cognito-email-sender",
                        "davdeploy-cognito-link",
                        "davdeploy-migrate",
                        "davdeploy-policy",
                        "davdeploy-worker",
                    )
                ],
            }
        )
    lines = summarize_simulation({"EvaluationResults": evaluations}, ACCOUNT_ID, REGION)

    assert len(lines) == 12
    assert all("decision=allowed" in line for line in lines)
    assert all("matched_policy_types=identity_policy" in line for line in lines)
    assert all("organizations_decision=denied" in line for line in lines)
    assert all("permissions_boundary_decision=allowed" in line for line in lines)
    assert all("654654474502" not in line for line in lines)
    assert all("private-policy-name" not in line for line in lines)
    assert all("arn:aws" not in line for line in lines)


def test_unexpected_resource_action_and_error_text_are_suppressed():
    bad_resource = {
        "EvaluationResults": [
            {
                "EvalActionName": "lambda:InvokeFunction",
                "ResourceSpecificResults": [
                    {
                        "EvalResourceName": (
                            f"arn:aws:lambda:{REGION}:{ACCOUNT_ID}:function:customer-secret"
                        ),
                        "EvalResourceDecision": "explicitDeny",
                    }
                ],
            }
        ]
    }
    assert summarize_simulation(bad_resource, ACCOUNT_ID, REGION) == [
        "iam_simulation_status=incomplete"
    ]
    raw_error = (
        "An error occurred (AccessDeniedException) when calling the "
        "SimulatePrincipalPolicy operation: private-identifier"
    )
    assert classify_simulation_error(raw_error) == "access_denied"
    assert "private-identifier" not in classify_simulation_error(raw_error)
