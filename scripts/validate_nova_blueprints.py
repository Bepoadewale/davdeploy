"""Validate representative deterministic blueprints with the pinned AWS provider.

This runs in CI without AWS credentials, remote state, a plan, or a model call.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from copy import deepcopy
from pathlib import Path

from davdeploy.generated_deployment_contract import WorkloadRequirements
from davdeploy.generated_plan_ownership import (
    UNTAGGABLE_RESOURCE_TYPES_WITH_STATE_OWNERSHIP,
    PlanOwnershipError,
    PlanOwnershipScope,
    inject_trusted_ownership_tags,
)
from davdeploy.generated_provider_validation import validate_generated_proposal
from davdeploy.generated_terraform_plan import GeneratedTerraformPlanRunner
from davdeploy.nova_blueprints import BlueprintContext, BlueprintSelection, compile_blueprint
from davdeploy.nova_plan_access import NovaPlanAccessError, build_nova_plan_access_policy

ROOT = Path(__file__).resolve().parents[1]
CASES = ((128, 1, False), (256, 30, False), (512, 60, False),
         (1024, 120, True), (256, 120, True))


def validate_case(root: Path, memory: int, timeout: int, relational: bool, case: int) -> None:
    region = "us-east-1"
    account = "123456789012"
    context = BlueprintContext(
        account_id=account, region=region, project_id=f"fixture-project-{case}",
        revision_id=f"fixture-revision-{case}", context_sha256="a" * 64,
        artifact_sha256="b" * 64, requirements=WorkloadRequirements(region=region),
        required_capabilities=("file_storage", "relational_data" if relational else "nosql_data", "jobs"),
        organization_id="fixture-org", environment_id="fixture-environment",
    )
    proposal = compile_blueprint(BlueprintSelection(
        blueprint="serverless-api-postgres-async-v1" if relational else "serverless-api-data-async-v1", memory_mb=memory,
        timeout_seconds=timeout, rationale="Synthetic workload fixture.",
    ), context)
    failures = []
    try:
        build_nova_plan_access_policy(proposal, account_id=account, region=region)
    except NovaPlanAccessError as error:
        failures.append(f"plan access: {error}")
    workspace = root / f"case-{case}"
    workspace.mkdir(parents=True, exist_ok=True)
    document = GeneratedTerraformPlanRunner._trusted_configuration(
        proposal, region, account, "1.14.7"
    )
    (workspace / "main.tf.json").write_text(json.dumps(document), encoding="utf-8")
    shutil.copyfile(ROOT / "apps/api/src/davdeploy/terraform-provider.lock.hcl", workspace / ".terraform.lock.hcl")
    subprocess.run(
        ["terraform", "init", "-backend=false", "-input=false", "-lockfile=readonly", "-no-color"],
        cwd=workspace, check=True, capture_output=True, text=True,
    )
    schema = subprocess.run(
        ["terraform", "providers", "schema", "-json"], cwd=workspace,
        check=True, capture_output=True, text=True,
    )
    provider_document = json.loads(schema.stdout)
    try:
        validate_generated_proposal(proposal, provider_document, expected_account_id=account, region=region)
    except ValueError as error:
        failures.append(f"provider schema: {error}")
    schemas = provider_document["provider_schemas"]["registry.terraform.io/hashicorp/aws"]["resource_schemas"]
    unowned = []
    for kind in document["resource"]:
        if not kind.startswith("aws_") or kind in UNTAGGABLE_RESOURCE_TYPES_WITH_STATE_OWNERSHIP:
            continue
        tags = schemas[kind]["block"].get("attributes", {}).get("tags", {})
        if (tags.get("type") != ["map", "string"] or not (tags.get("optional") or tags.get("required"))
                or tags.get("sensitive") is True):
            unowned.append(kind)
    if unowned:
        failures.append("no supported ownership mechanism: " + ", ".join(sorted(unowned)))
    try:
        inject_trusted_ownership_tags(
            deepcopy(document), provider_document,
            PlanOwnershipScope(organization_id="fixture-org", workspace_id="fixture-workspace",
                               project_id="fixture-project", plan_id="fixture-plan", revision_id="fixture-revision"),
            remote_state_id="12345678-1234-4234-8234-123456789012",
            remote_state_scope_sha256="a" * 64, expected_remote_state_scope_sha256="a" * 64,
        )
    except PlanOwnershipError as error:
        failures.append(f"ownership: {error}")
    try:
        subprocess.run(["terraform", "validate", "-no-color"], cwd=workspace, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as error:
        failures.append(f"Terraform validation: {error.stderr}")
    if failures:
        raise ValueError("; ".join(failures))


def main() -> int:
    root = Path(os.environ["RUNNER_TEMP"]) / "nova-blueprint-fixtures"
    root.mkdir(parents=True, exist_ok=True)
    cache = root / "provider-cache"
    cache.mkdir(exist_ok=True)
    os.environ["TF_PLUGIN_CACHE_DIR"] = str(cache)
    failures = []
    for number, (memory, timeout, relational) in enumerate(CASES, 1):
        try:
            validate_case(root, memory, timeout, relational, number)
            print(f"case {number}: passed")
        except (ValueError, OSError, subprocess.CalledProcessError) as error:
            details = error.stderr if isinstance(error, subprocess.CalledProcessError) else str(error)
            failures.append(f"case {number}: {details}")
    for failure in failures:
        print(failure)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
