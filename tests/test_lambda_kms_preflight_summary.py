from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/summarize_lambda_kms_preflight.py"
SPEC = importlib.util.spec_from_file_location("lambda_kms_preflight_summary", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
lambda_kms_preflight_summary = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(lambda_kms_preflight_summary)
key_label = lambda_kms_preflight_summary.key_label
summarize = lambda_kms_preflight_summary.summarize


def test_known_kms_key_arns_map_to_fixed_labels():
    cognito_email_key = "arn:aws:kms:us-east-1:654654474502:key/"
    release_key = "arn:aws:kms:us-east-1:654654474502:key/"
    assert key_label(cognito_email_key + "f08afbab-20b6-4dd4-9efb-842c1c688322") == (
        "cognito_email"
    )
    assert key_label(release_key + "3ca51d87-5080-4dd6-9e0b-ecaa743f54db") == (
        "lambda_release"
    )


def test_unknown_key_arn_does_not_leak_identifier():
    unknown_key = "arn:aws:kms:us-east-1:654654474502:key/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    summary = summarize(
        "policy",
        "ok",
        {"Code": {"SourceKMSKeyArn": unknown_key}, "Configuration": {}},
    )

    assert "code_kms_key=other_customer_managed_key" in summary
    assert unknown_key not in summary
    assert "654654474502" not in summary


def test_fixed_lambda_label_and_safe_error_classification():
    summary = summarize(
        "cognito_email_sender",
        "ok",
        {
            "Code": {
                "ErrorCode": "KMSAccessDeniedException",
                "SourceKMSKeyArn": (
                    "arn:aws:kms:us-east-1:654654474502:key/"
                    "f08afbab-20b6-4dd4-9efb-842c1c688322"
                ),
            },
            "Configuration": {"KMSKeyArn": None},
        },
    )

    assert summary == (
        "resource=aws_lambda_function.cognito_email_sender api_status=ok "
        "code_error=kms_access_denied code_kms_key=cognito_email config_kms_key=none"
    )


def test_unavailable_api_and_invalid_payload_emit_only_safe_labels():
    summary = summarize("cognito_link", "unavailable", {})
    assert summary == (
        "resource=aws_lambda_function.cognito_link api_status=unavailable "
        "code_error=none code_kms_key=none config_kms_key=none"
    )


def test_unknown_function_label_is_rejected():
    try:
        summarize("customer-secret-function", "ok", {})
    except ValueError as error:
        assert str(error) == "unknown function label"
    else:
        raise AssertionError("unknown function label was accepted")
