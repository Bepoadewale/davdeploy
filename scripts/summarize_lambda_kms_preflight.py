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


def summarize(function_label: str, api_status: str, response: dict[str, Any]) -> str:
    """Summarize only fixed function, API, error, and KMS key labels."""
    if function_label not in FUNCTION_LABELS:
        raise ValueError("unknown function label")
    if api_status not in {"ok", "unavailable"}:
        raise ValueError("unknown API status")
    code = response.get("Code")
    configuration = response.get("Configuration")
    code = code if isinstance(code, dict) else {}
    configuration = configuration if isinstance(configuration, dict) else {}
    return (
        f"resource=aws_lambda_function.{function_label} api_status={api_status} "
        f"code_error={error_label(code.get('ErrorCode'))} "
        f"code_kms_key={key_label(code.get('SourceKMSKeyArn'))} "
        f"config_kms_key={key_label(configuration.get('KMSKeyArn'))}"
    )


def main() -> int:
    if len(sys.argv) != 3:
        print(
            "Usage: summarize_lambda_kms_preflight.py <function-label> <api-status>",
            file=sys.stderr,
        )
        return 2
    label, api_status = sys.argv[1:]
    try:
        response = json.load(sys.stdin)
        if not isinstance(response, dict):
            raise TypeError("response must be an object")
        print(summarize(label, api_status, response))
    except (json.JSONDecodeError, TypeError, ValueError):
        if label not in FUNCTION_LABELS:
            print(
                "Lambda KMS preflight failed; unknown function label suppressed.",
                file=sys.stderr,
            )
            return 2
        print(summarize(label, "unavailable", {}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
