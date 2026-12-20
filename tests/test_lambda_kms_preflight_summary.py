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
classify_cli_error = lambda_kms_preflight_summary.classify_cli_error
classify_denial_reason = lambda_kms_preflight_summary.classify_denial_reason
classify_caller_role = lambda_kms_preflight_summary.classify_caller_role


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
        "get_function",
        "ok",
        {"Code": {"SourceKMSKeyArn": unknown_key}, "Configuration": {}},
    )

    assert "code_kms_key=other_customer_managed_key" in summary
    assert unknown_key not in summary
    assert "654654474502" not in summary


def test_fixed_lambda_label_and_safe_error_classification():
    summary = summarize(
        "cognito_email_sender",
        "get_function",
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
        "resource=aws_lambda_function.cognito_email_sender api_operation=get_function "
        "api_status=ok denial_reason=none "
        "code_error=kms_access_denied code_kms_key=cognito_email config_kms_key=none"
    )


def test_unavailable_api_and_invalid_payload_emit_only_safe_labels():
    summary = summarize("cognito_link", "get_function_configuration", "unavailable", {})
    assert summary == (
        "resource=aws_lambda_function.cognito_link api_operation=get_function_configuration "
        "api_status=unavailable denial_reason=none "
        "code_error=none code_kms_key=none config_kms_key=none"
    )


def test_unknown_function_label_is_rejected():
    try:
        summarize("customer-secret-function", "get_function", "ok", {})
    except ValueError as error:
        assert str(error) == "unknown function label"
    else:
        raise AssertionError("unknown function label was accepted")


def test_cli_errors_map_to_fixed_safe_categories():
    raw_error = (
        "An error occurred (AccessDeniedException) when calling the GetFunction operation: "
        "User arn:aws:sts::654654474502:assumed-role/private/session cannot access secret-marker"
    )
    assert classify_cli_error(raw_error) == "access_denied"
    assert classify_cli_error(
        "An error occurred (KMSAccessDeniedException) when calling the GetFunction operation"
    ) == "kms_access_denied"
    assert classify_cli_error(
        "An error occurred (ResourceNotFoundException) when calling the GetFunctionConfiguration operation"
    ) == "resource_not_found"
    assert classify_cli_error("unrecognized private error secret-marker") == "other_error"
    assert "secret-marker" not in classify_cli_error(raw_error)


def test_denial_reason_classification_uses_fixed_labels_and_suppresses_private_text():
    cases = {
        "explicit deny in a service control policy": "service_control_policy_deny",
        "no identity-based policy allows the action": "identity_policy_no_allow",
        "explicit deny in a permissions boundary": "permissions_boundary_deny",
        "explicit deny in a VPC endpoint policy": "endpoint_policy_deny",
        "explicit deny in a resource-based policy": "resource_policy_deny",
        "KMS access is denied for kms:Decrypt": "kms_access_denied",
        "explicit deny from unknown policy secret-marker": "explicit_deny_unclassified",
        "opaque private failure secret-marker": "unclassified",
    }
    for message, expected in cases.items():
        actual = classify_denial_reason(message)
        assert actual == expected
        assert "secret-marker" not in actual


def test_caller_role_is_classified_without_emitting_arn():
    expected_arn = (
        "arn:aws:sts::654654474502:assumed-role/"
        "davdeploy-terraform-plan-github/GitHubActions"
    )
    wrong_arn = "arn:aws:iam::654654474502:user/private-user"
    assert classify_caller_role(expected_arn, "654654474502") == "expected_plan_role"
    assert classify_caller_role(wrong_arn, "654654474502") == "unexpected_role"
    assert expected_arn not in classify_caller_role(expected_arn, "654654474502")
