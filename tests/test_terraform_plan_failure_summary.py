from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/summarize_terraform_failure.py"
SPEC = importlib.util.spec_from_file_location("terraform_plan_failure_summary", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
terraform_plan_failure_summary = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(terraform_plan_failure_summary)
classify_diagnostic_categories = terraform_plan_failure_summary.classify_diagnostic_categories
allowlisted_aws_actions = terraform_plan_failure_summary.allowlisted_aws_actions
allowlisted_terraform_resource_types = (
    terraform_plan_failure_summary.allowlisted_terraform_resource_types
)
allowlisted_terraform_resource_addresses = (
    terraform_plan_failure_summary.allowlisted_terraform_resource_addresses
)
summarize_file = terraform_plan_failure_summary.summarize_file


def test_diagnostic_categories_are_fixed_allowlisted_labels():
    assert classify_diagnostic_categories(
        "AccessDeniedException: user secret-marker is not authorized to perform action"
    ) == ("aws_explicit_access_denial",)
    assert classify_diagnostic_categories("The request is not authorized") == (
        "authorization_wording_without_aws_code",
    )
    assert classify_diagnostic_categories("Error: context deadline exceeded") == (
        "network_or_timeout",
    )
    assert classify_diagnostic_categories("Error: invalid index") == (
        "terraform_configuration_error",
    )
    assert classify_diagnostic_categories("unrecognized provider output") == (
        "terraform_plan_unknown_failure",
    )


def test_only_allowlisted_aws_service_actions_are_reported():
    assert allowlisted_aws_actions(
        "operation error IAM: GetRolePolicy, api error AccessDenied"
    ) == ("iam:GetRolePolicy",)
    assert allowlisted_aws_actions(
        "operation error PrivateService: GetSecretContents, api error AccessDenied"
    ) == ()
    assert allowlisted_aws_actions(
        "operation error Lambda: GetFunction, api error AccessDenied"
    ) == ("lambda:GetFunction",)
    assert allowlisted_aws_actions(
        "operation error Lambda: ReadSecretEnvironment, api error AccessDenied"
    ) == ()


def test_only_control_plane_terraform_resource_types_are_reported():
    assert allowlisted_terraform_resource_types(
        "Error at aws_iam_role_policy.deploy: aws_lambda_function and aws_private_secret"
    ) == ("aws_iam_role_policy", "aws_lambda_function")


def test_only_declared_lambda_resource_addresses_are_reported():
    assert allowlisted_terraform_resource_addresses(
        "Error reading aws_lambda_function.api and aws_lambda_function.unknown_secret"
    ) == ("aws_lambda_function.api",)
    assert allowlisted_terraform_resource_addresses(
        "Error reading aws_iam_role.secret_customer_role"
    ) == ()


def test_summary_never_emits_raw_diagnostic_text(tmp_path: Path):
    marker = "private-secret-marker-123"
    diagnostics = tmp_path / "terraform.stderr"
    diagnostics.write_text(
        f"AccessDeniedException for resource arn:aws:iam::123456789012:role/private: {marker}",
        encoding="utf-8",
    )

    summary = summarize_file(diagnostics)

    assert "aws_explicit_access_denial" in summary
    assert "aws_actions=iam:GetRolePolicy" not in summary
    assert marker not in summary
    assert "123456789012" not in summary
    assert "AccessDeniedException" not in summary


def test_summary_reports_resource_type_but_not_resource_address_or_value(tmp_path: Path):
    marker = "private-secret-marker-456"
    diagnostics = tmp_path / "terraform.stderr"
    diagnostics.write_text(
        f"Error: reading aws_iam_role_policy.secret_policy: {marker}",
        encoding="utf-8",
    )

    summary = summarize_file(diagnostics)

    assert "terraform_resource_types=aws_iam_role_policy" in summary
    assert "secret_policy" not in summary
    assert marker not in summary


def test_summary_reports_only_allowlisted_resource_addresses(tmp_path: Path):
    marker = "private-secret-marker-789"
    diagnostics = tmp_path / "terraform.stderr"
    diagnostics.write_text(
        f"AccessDeniedException for aws_lambda_function.api and {marker} "
        "aws_lambda_function.unknown_secret",
        encoding="utf-8",
    )

    summary = summarize_file(diagnostics)

    assert "terraform_resource_addresses=aws_lambda_function.api" in summary
    assert "unknown_secret" not in summary
    assert marker not in summary
