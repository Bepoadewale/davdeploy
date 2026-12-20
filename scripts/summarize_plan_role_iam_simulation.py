"""Summarize IAM simulation results as fixed Lambda labels."""

from __future__ import annotations

import json
import re
import sys
from typing import Any

FUNCTION_LABELS = {
    "davdeploy-api": "api",
    "davdeploy-cognito-email-sender": "cognito_email_sender",
    "davdeploy-cognito-link": "cognito_link",
    "davdeploy-migrate": "migrate",
    "davdeploy-policy": "policy",
    "davdeploy-worker": "worker",
}
API_OPERATIONS = {
    "lambda:GetFunction": "get_function",
    "lambda:GetFunctionConfiguration": "get_function_configuration",
}
DECISIONS = {
    "allowed": "allowed",
    "explicitdeny": "explicit_deny",
    "implicitdeny": "implicit_deny",
}
POLICY_TYPES = {
    "iam policy": "identity_policy",
    "permissions boundary": "permissions_boundary",
    "resource policy": "resource_policy",
    "service control policy": "service_control_policy",
    "organizations scp": "service_control_policy",
    "organization policy": "organization_policy",
    "resource control policy": "resource_control_policy",
    "organizations rcp": "resource_control_policy",
}
SIMULATION_ERROR_PATTERN = re.compile(
    r"An error occurred \(([A-Za-z0-9]+)\) when calling the "
    r"SimulatePrincipalPolicy operation",
    re.IGNORECASE,
)
SIMULATION_ERROR_LABELS = {
    "accessdeniedexception": "access_denied",
    "throttlingexception": "throttled",
    "toomanyrequestsexception": "throttled",
}


def function_label(resource_arn: Any, account_id: str, region: str) -> str | None:
    """Map only exact expected function ARNs to fixed labels."""
    if not isinstance(resource_arn, str):
        return None
    prefix = f"arn:aws:lambda:{region}:{account_id}:function:"
    name = resource_arn.removeprefix(prefix)
    return FUNCTION_LABELS.get(name) if name != resource_arn else None


def decision_label(value: Any) -> str:
    """Return an allowlisted simulator decision."""
    if not isinstance(value, str):
        return "unknown"
    return DECISIONS.get(value.lower(), "unknown")


def policy_type_labels(statements: Any) -> str:
    """Return fixed policy-type labels, never policy names or statements."""
    if not isinstance(statements, list):
        return "none"
    labels = set()
    for statement in statements:
        if isinstance(statement, dict):
            source_type = statement.get("SourcePolicyType")
            if isinstance(source_type, str):
                label = POLICY_TYPES.get(source_type.lower())
                if label:
                    labels.add(label)
    return ",".join(sorted(labels)) or "none"


def boolean_decision(details: Any, detail_key: str, value_key: str) -> str:
    """Read an optional simulator policy-category boolean safely."""
    if not isinstance(details, dict):
        return "not_returned"
    detail = details.get(detail_key)
    if not isinstance(detail, dict) or value_key not in detail:
        return "not_returned"
    value = detail[value_key]
    if not isinstance(value, bool):
        return "unknown"
    return "allowed" if value else "denied"


def summarize_simulation(response: Any, account_id: str, region: str) -> list[str]:
    """Summarize all expected action/resource pairs or fail closed."""
    if not re.fullmatch(r"[0-9]{12}", account_id):
        return ["iam_simulation_status=unavailable"]
    if not re.fullmatch(r"[a-z0-9-]+", region) or not isinstance(response, dict):
        return ["iam_simulation_status=unavailable"]
    evaluations = response.get("EvaluationResults")
    if not isinstance(evaluations, list):
        return ["iam_simulation_status=unavailable"]

    rows: dict[tuple[str, str], str] = {}
    expected_pairs = {
        (operation, label)
        for operation in API_OPERATIONS.values()
        for label in FUNCTION_LABELS.values()
    }
    for evaluation in evaluations:
        if not isinstance(evaluation, dict):
            continue
        operation = API_OPERATIONS.get(evaluation.get("EvalActionName"))
        if operation is None:
            continue
        details = evaluation.get("EvalDecisionDetails")
        organizations = boolean_decision(
            details, "OrganizationsDecisionDetail", "AllowedByOrganizations"
        )
        permissions_boundary = boolean_decision(
            details, "PermissionsBoundaryDecisionDetail", "AllowedByPermissionsBoundary"
        )
        results = evaluation.get("ResourceSpecificResults")
        if not isinstance(results, list):
            continue
        for result in results:
            if not isinstance(result, dict):
                continue
            label = function_label(result.get("EvalResourceName"), account_id, region)
            if label is None:
                continue
            pair = (operation, label)
            if pair not in expected_pairs or pair in rows:
                continue
            missing = result.get("MissingContextValues")
            missing_count = len(missing) if isinstance(missing, list) else 0
            rows[pair] = (
                f"iam_simulation_status=ok resource=aws_lambda_function.{label} "
                f"api_operation={operation} "
                f"decision={decision_label(result.get('EvalResourceDecision'))} "
                f"matched_policy_types={policy_type_labels(result.get('MatchedStatements'))} "
                f"organizations_decision={organizations} "
                f"permissions_boundary_decision={permissions_boundary} "
                f"missing_context_count={missing_count}"
            )
    if set(rows) != expected_pairs:
        return ["iam_simulation_status=incomplete"]
    return [rows[pair] for pair in sorted(rows)]


def classify_simulation_error(error_text: str) -> str:
    """Extract only an allowlisted IAM simulator API error category."""
    match = SIMULATION_ERROR_PATTERN.search(error_text[:16 * 1024])
    if match is None:
        return "other_error"
    return SIMULATION_ERROR_LABELS.get(match.group(1).lower(), "other_error")


def main() -> int:
    if len(sys.argv) == 2 and sys.argv[1] == "--error":
        print(f"iam_simulation_status={classify_simulation_error(sys.stdin.read(16 * 1024))}")
        return 0
    if len(sys.argv) != 3:
        print("Invalid IAM simulation summary arguments.", file=sys.stderr)
        return 2
    try:
        response = json.load(sys.stdin)
    except json.JSONDecodeError:
        print("iam_simulation_status=unavailable")
        return 0
    print("\n".join(summarize_simulation(response, sys.argv[1], sys.argv[2])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
