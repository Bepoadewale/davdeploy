from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def workflow(name: str) -> str:
    return (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")


def test_serverless_plan_and_apply_are_manual_and_separate() -> None:
    plan = workflow("terraform-plan.yml")
    apply = workflow("terraform-apply.yml")

    assert "workflow_dispatch:" in plan
    assert "workflow_dispatch:" in apply
    assert "github.ref == 'refs/heads/main'" in plan
    assert "github.ref == 'refs/heads/main'" in apply
    assert "terraform plan -input=false -out=tfplan" in plan
    assert "terraform apply -input=false tfplan" in apply
    assert "terraform plan " not in apply
    assert "APPLY_SAVED_SERVERLESS_PLAN" in apply


def test_protected_plan_requires_executed_same_commit_canary() -> None:
    plan = workflow("terraform-plan.yml")
    canary = workflow("hosted-environment-canary.yml")

    assert "canary_run_id:" in plan
    assert '.head_sha == $sha' in plan
    assert '.event == "workflow_dispatch"' in plan
    assert '.name == "canary" and .status == "completed" and .conclusion == "success"' in plan
    assert 'actions/runs/${CANARY_RUN_ID}/jobs?per_page=100' in plan
    assert 'get-foundation-model-availability' in canary
    assert 'aws lambda get-function-configuration' in canary


def test_hosted_canary_preflights_customer_template_hashes() -> None:
    canary = workflow("hosted-environment-canary.yml")

    assert "AWS_CONNECTION_TEMPLATE_URL: ${{ vars.AWS_CONNECTION_TEMPLATE_URL }}" in canary
    assert "AWS_CONNECT_TEMPLATE_URL: ${{ vars.AWS_CONNECT_TEMPLATE_URL || '' }}" in canary
    assert "NOVA_APPLY_ROLE_TEMPLATE_URL: ${{ vars.NOVA_APPLY_ROLE_TEMPLATE_URL || '' }}" in canary
    assert 'sha256sum "${file}"' in canary
    assert 'check_template customer_discovery_template' in canary
    assert 'check_template customer_connect_template' in canary
    assert 'check_template customer_apply_template' in canary
    assert 'status "$label" fail; failed=1' in canary
    assert 'Customer template preflight failed. Do not run a protected plan.' in canary
    assert canary.index("Customer template preflight failed") < canary.index('actual_account=')


def test_serverless_workflows_use_one_production_state() -> None:
    plan = workflow("terraform-plan.yml")
    apply = workflow("terraform-apply.yml")

    assert "options: [staging, production]" not in plan
    assert "inputs.environment" not in plan
    assert "TF_VAR_environment" not in plan
    assert 'key=serverless-control-plane/terraform.tfstate' in plan
    assert 'key=serverless-control-plane/terraform.tfstate' in apply
    assert '--arg deployment "production"' in plan
    assert "Unsupported saved-plan manifest" in apply
    assert "Saved plan is not for the production control plane" in apply


def test_serverless_terraform_uses_canonical_production_namespace() -> None:
    root = ROOT / "infrastructure" / "terraform" / "serverless-control-plane"
    variables = (root / "variables.tf").read_text(encoding="utf-8")
    main = (root / "main.tf").read_text(encoding="utf-8")

    assert 'variable "environment"' not in variables
    assert 'name = "davdeploy"' in main
    assert 'Environment = "production"' in main
    assert "var.environment" not in main


def test_apply_verifies_exact_successful_saved_plan() -> None:
    apply = workflow("terraform-apply.yml")
    dispatch = apply.split("permissions:", maxsplit=1)[0]

    assert "plan_run_id" not in dispatch
    assert "plan_run_attempt" not in dispatch
    assert '"Terraform plan"' in apply
    assert '".github/workflows/terraform-plan.yml"' in apply
    assert '"workflow_dispatch"' in apply
    assert '"success"' in apply
    assert '"main"' in apply
    assert "actions/workflows/terraform-plan.yml/runs" in apply
    assert "select(.head_sha == $sha)" in apply
    assert "No manual Terraform plan exists for the current main commit" in apply
    assert 'test "${plan_sha}" = "${GITHUB_SHA}"' in apply
    assert "steps.plan_run.outputs.run_id" in apply
    assert "steps.plan_run.outputs.run_attempt" in apply
    assert "plan_run_attempt" in apply
    assert "manifest_version" in apply
    assert "production" in apply
    assert "sha256sum --check --strict" in apply
    assert "actions: read" in apply
    assert "environment: terraform-apply" in apply


def test_apply_invokes_and_verifies_release_migrations_after_saved_plan() -> None:
    apply = workflow("terraform-apply.yml")

    apply_position = apply.index("terraform apply -input=false tfplan")
    refresh_position = apply.index("Refresh the short-lived apply session")
    migration_position = apply.index("Run and verify database migrations")
    assert apply_position < refresh_position < migration_position
    # The version is Dependabot's to move; tests/test_supply_chain.py enforces SHA pinning.
    assert apply.count("uses: aws-actions/configure-aws-credentials@") == 2
    assert "unset-current-credentials: true" in apply
    assert "terraform output -raw migration_function_name" in apply
    assert "aws lambda invoke" in apply
    assert "migrations-complete" in apply
    assert "FunctionError" in apply


def test_legacy_cloud_pilot_cannot_apply() -> None:
    pilot = workflow("cloud-pilot.yml")

    assert "options: [plan, destroy]" in pilot
    assert "APPLY_DAVDEPLOY_PILOT" not in pilot


def test_protected_plan_refuses_a_stale_customer_template_url() -> None:
    """New customers install whatever these URLs serve; they must be the repo's current templates."""
    plan = workflow("terraform-plan.yml")
    validation = plan[plan.index("Validate required configuration and AWS identity"):]
    validation = validation[:validation.index("- name:", 10)]

    assert 'require_current_template "${TF_VAR_aws_connection_template_url}" ' \
        "infrastructure/cloudformation/customer-discovery-role.yaml" in validation
    assert 'require_current_template "${TF_VAR_nova_apply_role_template_url}" ' \
        "infrastructure/cloudformation/customer-nova-apply-role.yaml" in validation
    assert 'sha256sum "${file}"' in validation


def test_migrations_retry_while_aurora_resumes_and_stop_on_any_other_error():
    """A paused database raises its own error, or SQLAlchemy wraps it (run 53261037173)."""
    import json
    import re
    import shutil
    import subprocess

    workflow = (ROOT / ".github/workflows/terraform-apply.yml").read_text()
    rule = re.search(r"if ! jq -e '(.*?)' migration-response\.json", workflow, re.DOTALL).group(1)
    jq = shutil.which("jq")
    assert jq

    def retried(kind, message):
        body = json.dumps({"errorType": kind, "errorMessage": message})
        return subprocess.run(
            [jq, "-e", rule], check=False, input=body, text=True, capture_output=True
        ).returncode == 0

    resuming = "An error occurred (DatabaseResumingException) when calling BeginTransaction"
    assert retried("DatabaseResumingException", resuming)
    assert retried("StatementError", resuming)
    assert not retried("StatementError", "relation does not exist")
    assert not retried("ProgrammingError", resuming)
