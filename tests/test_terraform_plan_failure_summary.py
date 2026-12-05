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
