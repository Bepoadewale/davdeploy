"""Emit fixed, non-sensitive Lambda code/config KMS preflight labels."""

from __future__ import annotations

import json
import re
import sys
from typing import Any

FUNCTION_LABELS = {
    "api",
    "cognito_email_sender",
    "cognito_link",
    "migrate",
    "policy",
    "worker",
}
KMS_KEY_LABELS = {
    "05e9ba01-576f-45a7-85a2-cf53d59a52c5": "terraform_plan",
    "3ca51d87-5080-4dd6-9e0b-ecaa743f54db": "lambda_release",
    "bff87a70-bd0d-4336-ad64-5a1b49937be9": "nova_state",
    "f08afbab-20b6-4dd4-9efb-842c1c688322": "cognito_email",
}
KMS_KEY_ARN_PATTERN = re.compile(
    r"^arn:aws(?:-[a-z]+)?:kms:[a-z0-9-]+:[0-9]{12}:key/([0-9a-f-]{36})$",
    re.IGNORECASE,
)
SAFE_ERROR_LABELS = {
    "accessdeniedexception": "access_denied",
    "kmsaccessdeniedexception": "kms_access_denied",
    "kmskeynotfoundexception": "kms_key_not_found",
}
MAX_CLI_ERROR_BYTES = 16 * 1024
AWS_CLI_ERROR_PATTERN = re.compile(
    r"An error occurred \(([A-Za-z0-9]+)\) when calling the "
    r"(GetFunction|GetFunctionConfiguration) operation",
    re.IGNORECASE,
)
SAFE_API_OPERATIONS = {"get_function", "get_function_configuration"}
SAFE_API_ERROR_LABELS = {
    "accessdeniedexception": "access_denied",
    "kmsaccessdeniedexception": "kms_access_denied",
    "invalidparametervalueexception": "invalid_request",
    "resourcenotfoundexception": "resource_not_found",
    "too many requests": "throttled",
    "toomanyrequestsexception": "throttled",
}


def classify_cli_error(error_text: str) -> str:
    """Extract only an allowlisted AWS CLI error category."""
    match = AWS_CLI_ERROR_PATTERN.search(error_text[:MAX_CLI_ERROR_BYTES])
    if match is None:
        return "other_error"
    return SAFE_API_ERROR_LABELS.get(match.group(1).lower(), "other_error")


def classify_denial_reason(error_text: str) -> str:
    """Map only known authorization phrases to fixed denial-source labels."""
    text = error_text[:MAX_CLI_ERROR_BYTES].lower()
    explicit_deny = "explicit deny" in text or "explicitly denied" in text
    if (
        "kms access is denied" in text
        or "kmsaccessdeniedexception" in text
        or re.search(r"\bkms:(decrypt|generateDataKey)\b", text)
    ):
        return "kms_access_denied"
    if "service control policy" in text or "organizations policy" in text:
        return "service_control_policy_deny" if explicit_deny else "service_control_policy_no_allow"
    if "permissions boundary" in text:
        return "permissions_boundary_deny" if explicit_deny else "permissions_boundary_no_allow"
    if "vpc endpoint policy" in text or "endpoint policy" in text:
        return "endpoint_policy_deny" if explicit_deny else "endpoint_policy_no_allow"
    if "resource-based policy" in text or "resource policy" in text:
        return "resource_policy_deny" if explicit_deny else "resource_policy_no_allow"
    if "identity-based policy" in text or "identity policy" in text:
        return "identity_policy_deny" if explicit_deny else "identity_policy_no_allow"
    if explicit_deny:
        return "explicit_deny_unclassified"
    return "unclassified"


def classify_caller_role(caller_arn: str, expected_account_id: str) -> str:
    """Return whether the caller is the expected protected plan role."""
    expected_prefix = (
        f"arn:aws:sts::{expected_account_id}:assumed-role/"
        "davdeploy-terraform-plan-github/"
    )
    return "expected_plan_role" if caller_arn.startswith(expected_prefix) else "unexpected_role"


def key_label(value: Any) -> str:
    """Map a KMS ARN to an allowlisted label without returning its identifier."""
    if not isinstance(value, str) or not value:
        return "none"
    match = KMS_KEY_ARN_PATTERN.fullmatch(value)
    if match is None:
        return "unrecognized_key_reference"
    return KMS_KEY_LABELS.get(match.group(1).lower(), "other_customer_managed_key")


def error_label(value: Any) -> str:
    """Return only a fixed classification for a provider error code."""
    if not isinstance(value, str) or not value:
        return "none"
    return SAFE_ERROR_LABELS.get(value.lower(), "other_error")


def summarize(
    function_label: str,
    api_operation: str,
    api_status: str,
    response: dict[str, Any],
    denial_reason: str = "none",
) -> str:
    """Summarize only fixed function, API, error, and KMS key labels."""
    if function_label not in FUNCTION_LABELS:
        raise ValueError("unknown function label")
    if api_operation not in SAFE_API_OPERATIONS:
        raise ValueError("unknown API operation")
    if api_status not in {
        "ok",
        "unavailable",
        "access_denied",
        "kms_access_denied",
        "invalid_request",
        "resource_not_found",
        "throttled",
        "other_error",
    }:
        raise ValueError("unknown API status")
    code = response.get("Code")
    configuration = response.get("Configuration")
    code = code if isinstance(code, dict) else {}
    configuration = configuration if isinstance(configuration, dict) else {}
    return (
        f"resource=aws_lambda_function.{function_label} api_operation={api_operation} "
        f"api_status={api_status} denial_reason={denial_reason} "
        f"code_error={error_label(code.get('ErrorCode'))} "
        f"code_kms_key={key_label(code.get('SourceKMSKeyArn'))} "
        f"config_kms_key={key_label(configuration.get('KMSKeyArn'))}"
    )


def main() -> int:
    if len(sys.argv) == 4 and sys.argv[1] == "--caller":
        _, caller_arn, expected_account_id = sys.argv[1:]
        print(f"preflight_identity={classify_caller_role(caller_arn, expected_account_id)}")
        return 0
    if len(sys.argv) != 4:
        print("Invalid Lambda KMS preflight arguments.", file=sys.stderr)
        return 2
    label, api_operation, api_status = sys.argv[1:]
    if label not in FUNCTION_LABELS:
        print(
            "Lambda KMS preflight failed; unknown function label suppressed.",
            file=sys.stderr,
        )
        return 2
    if api_status == "error":
        error_text = sys.stdin.read(MAX_CLI_ERROR_BYTES)
        error_category = classify_cli_error(error_text)
        denial_reason = (
            classify_denial_reason(error_text)
            if error_category in {"access_denied", "kms_access_denied"}
            else "none"
        )
        print(summarize(label, api_operation, error_category, {}, denial_reason))
        return 0
    try:
        response = json.load(sys.stdin)
        if not isinstance(response, dict):
            raise TypeError("response must be an object")
        print(summarize(label, api_operation, api_status, response))
    except (json.JSONDecodeError, TypeError, ValueError):
        if label not in FUNCTION_LABELS:
            print(
                "Lambda KMS preflight failed; unknown function label suppressed.",
                file=sys.stderr,
            )
            return 2
        print(summarize(label, api_operation, "unavailable", {}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
