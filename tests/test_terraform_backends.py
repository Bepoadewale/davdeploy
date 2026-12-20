"""Every Terraform root either declares its backend or is explicitly local or plan-only."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TERRAFORM = ROOT / "infrastructure" / "terraform"
VALIDATED_ROOTS = re.compile(r"^\s+(infrastructure/terraform/\S+)\s*$", re.MULTILINE)
BACKEND = re.compile(r'^\s*backend\s+"[a-z0-9_]+"\s*\{', re.MULTILINE)

# Roots that intentionally keep no remote backend. Each is plan-only (`init -backend=false`)
# or documents its local state in its README.
LOCAL_OR_PLAN_ONLY = {
    "bootstrap",
    "customer-workload-ecs-express-pilot",
    "module-validation/batch-private-endpoints",
    "module-validation/serverless-api",
    "renderers/app-runner-plan",
}


def validated_roots() -> list[str]:
    script = (ROOT / "scripts" / "terraform-validate.sh").read_text(encoding="utf-8")
    roots = [path.removeprefix("infrastructure/terraform/") for path in VALIDATED_ROOTS.findall(script)]
    assert roots
    return roots


def declares_backend(root: str) -> bool:
    return any(
        BACKEND.search(path.read_text(encoding="utf-8")) for path in (TERRAFORM / root).glob("*.tf")
    )


def test_roots_declare_a_backend_unless_explicitly_local_or_plan_only() -> None:
    missing = [
        root
        for root in validated_roots()
        if root not in LOCAL_OR_PLAN_ONLY and not declares_backend(root)
    ]
    assert missing == []


def test_local_or_plan_only_roots_really_have_no_backend() -> None:
    assert [root for root in sorted(LOCAL_OR_PLAN_ONLY) if declares_backend(root)] == []


def test_runners_that_pass_s3_settings_target_roots_with_a_backend() -> None:
    for root, runner in (
        ("pilot", "scripts/pilot-cloud.sh"),
        ("customer-workload-serverless-api", "scripts/customer-workload-serverless-api.sh"),
    ):
        assert "-backend-config=" in (ROOT / runner).read_text(encoding="utf-8")
        assert declares_backend(root), root
