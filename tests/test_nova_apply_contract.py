from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from davdeploy.generated_plan_artifacts import (
    S3GeneratedPlanArtifactStore,
    canonical_json_digest,
)
from davdeploy.generated_plan_pricing import PlanPricingStatus, _evidence
from davdeploy.nova_apply_access import build_nova_apply_access_policy
from davdeploy.nova_apply_contract import (
    NovaApplyContractError,
    validate_nova_apply_request,
)
from davdeploy.terraform_state import terraform_state_scope_digest


def _request_document(*, now: datetime | None = None) -> dict:
    current = now or datetime.now(UTC)
    run_id = str(uuid4())
    source_plan_run_id = str(uuid4())
    organization_id = str(uuid4())
    project_id = str(uuid4())
    revision_id = str(uuid4())
    environment_id = str(uuid4())
    project = "davdeploy-nova-apply"
    build_arn = f"arn:aws:codebuild:us-east-1:654654474502:build/{project}:build-abc123"
    plan = {
        "bucket": "davdeploy-plans-654654474502",
        "key": S3GeneratedPlanArtifactStore._key(
            organization_id, project_id, revision_id, source_plan_run_id, "a" * 64
        ),
        "version_id": "plan-version-1",
        "size_bytes": 512,
        "sha256": "a" * 64,
    }
    workspace = {
        "bucket": "davdeploy-plans-654654474502",
        "key": S3GeneratedPlanArtifactStore._key(
            organization_id,
            project_id,
            revision_id,
            source_plan_run_id,
            "b" * 64,
            artifact_kind="workspace",
        ),
        "version_id": "workspace-version-1",
        "size_bytes": 1024,
        "sha256": "b" * 64,
    }
    pricing_evidence = _evidence(
        status=PlanPricingStatus.COMPLETE,
        region="us-east-1",
        currency="USD",
        captured_at=current.isoformat(),
        budget=100_000,
        document={},
        lines=(),
        findings=(),
        persisted_context_sha256="d" * 64,
    )
    pricing_document = pricing_evidence.as_manifest_document()
    apply_access = build_nova_apply_access_policy(
        {
            "resource_changes": [
                {
                    "mode": "managed",
                    "type": "aws_s3_bucket",
                    "address": "aws_s3_bucket.example",
                    "change": {
                        "actions": ["create"],
                        "before": None,
                        "after": {"bucket": "nova-test-bucket"},
                    },
                }
            ]
        },
        account_id="654654474502",
        region="us-east-1",
    )
    manifest = {
        "tenant": {
            "organization_id": organization_id,
            "project_id": project_id,
            "revision_id": revision_id,
        },
        "target": {"account_id": "654654474502", "region": "us-east-1"},
        "remote_state": {
            "state_id": str(uuid4()),
            "scope_sha256": terraform_state_scope_digest(
                organization_id=organization_id,
                project_id=project_id,
                environment_id=environment_id,
                target_account_id="654654474502",
                region="us-east-1",
            ),
        },
        "digests": {
            "saved_plan_sha256": plan["sha256"],
            "workspace_sha256": workspace["sha256"],
            "pricing_evidence_sha256": pricing_document["evidence_sha256"],
            "pricing_context_sha256": pricing_document["pricing_context_sha256"],
            "plan_json_sha256": pricing_document["plan_json_sha256"],
        },
        "policy": {
            "verdict": "REVIEW_REQUIRED",
            "human_approval_required": True,
        },
        "customer_apply_access": {
            "status": "READY",
            "version": apply_access.version,
            "session_policy_sha256": apply_access.sha256,
            "session_policy": apply_access.document,
        },
        "planning_boundary": {"approval_allowed": True, "execution_allowed": True},
        "pricing": pricing_evidence.safe_summary(),
        "pricing_evidence": pricing_document,
        "artifact": {key: value for key, value in plan.items() if key != "sha256"},
        "execution_workspace": workspace,
    }
    manifest_sha256 = canonical_json_digest(manifest)
    return {
        "contract": "davdeploy.nova-apply-request.v1",
        "run_id": run_id,
        "codebuild_project": project,
        "codebuild_build_arn": build_arn,
        "tenant": {
            "organization_id": organization_id,
            "project_id": project_id,
            "revision_id": revision_id,
            "artifact_id": "artifact-1",
            "source_plan_run_id": source_plan_run_id,
            "environment_id": environment_id,
        },
        "target_account_id": "654654474502",
        "region": "us-east-1",
        "manifest": deepcopy(manifest),
        "manifest_sha256": manifest_sha256,
        "approval": {
            "approval_id": "approval-1",
            "state": "APPROVED",
            "organization_id": organization_id,
            "project_id": project_id,
            "revision_id": revision_id,
            "artifact_id": "artifact-1",
            "approved_manifest_sha256": manifest_sha256,
            "approver_subject": "admin-1",
        },
        "saved_plan": deepcopy(plan),
        "execution_workspace": deepcopy(workspace),
        "authorization": {
            "subject": "admin-1",
            "policy_version": "workspace-authorization-v1",
            "checked_at": current.isoformat(),
            "expires_at": (current + timedelta(minutes=4)).isoformat(),
        },
    }


def _validate(document: dict, *, now: datetime | None = None):
    return validate_nova_apply_request(
        document,
        expected_run_id=document["run_id"],
        expected_codebuild_project="davdeploy-nova-apply",
        expected_codebuild_build_arn=document["codebuild_build_arn"],
        expected_artifact_bucket="davdeploy-plans-654654474502",
        now=now,
    )


def test_accepts_exact_fresh_priced_approval_and_both_artifact_versions():
    document = _request_document()

    accepted = _validate(document)

    assert accepted.run_id == document["run_id"]
    assert accepted.saved_plan.version_id == "plan-version-1"
    assert accepted.execution_workspace.version_id == "workspace-version-1"


def test_lambda_apply_manifest_requires_valid_source_revision_provenance():
    document = _request_document()
    revision_sha256 = "e" * 64
    document["manifest"]["digests"]["customer_revision_sha256"] = revision_sha256
    source = {
        "build_run_id": "source-build-1",
        "repository": "https://github.com/example/customer",
        "source_commit": "a" * 40,
        "revision_id": document["tenant"]["revision_id"],
        "revision_sha256": revision_sha256,
        "artifact_sha256": "b" * 64,
        "artifact_size_bytes": 512,
    }
    document["manifest"]["manifest_version"] = 23
    document["manifest"]["source_artifact"] = source
    manifest_sha256 = canonical_json_digest(document["manifest"])
    document["manifest_sha256"] = manifest_sha256
    document["approval"]["approved_manifest_sha256"] = manifest_sha256

    assert _validate(document).manifest["source_artifact"] == source

    document["manifest"].pop("source_artifact")
    manifest_sha256 = canonical_json_digest(document["manifest"])
    document["manifest_sha256"] = manifest_sha256
    document["approval"]["approved_manifest_sha256"] = manifest_sha256
    with pytest.raises(NovaApplyContractError, match="source provenance is missing"):
        _validate(document)


def test_requires_staged_artifacts_to_match_only_the_active_apply_build():
    document = _request_document()
    prefix = (
        "plans/nova-generated/apply-builds/"
        f"{document['codebuild_build_arn']}/artifacts/{document['run_id']}/"
    )
    document["staged_saved_plan"] = {
        **document["saved_plan"],
        "key": prefix + "saved.tfplan",
        "version_id": "staged-plan-version",
    }
    document["staged_execution_workspace"] = {
        **document["execution_workspace"],
        "key": prefix + "execution-workspace.tar.gz",
        "version_id": "staged-workspace-version",
    }

    accepted = validate_nova_apply_request(
        document,
        expected_run_id=document["run_id"],
        expected_codebuild_project=document["codebuild_project"],
        expected_codebuild_build_arn=document["codebuild_build_arn"],
        expected_artifact_bucket="davdeploy-plans-654654474502",
        require_staged_artifacts=True,
    )
    assert accepted.staged_saved_plan.key == prefix + "saved.tfplan"

    document["staged_execution_workspace"]["key"] = (
        document["staged_execution_workspace"]["key"].replace(document["run_id"], str(uuid4()))
    )
    with pytest.raises(NovaApplyContractError, match="staged artifact binding"):
        validate_nova_apply_request(
            document,
            expected_run_id=document["run_id"],
            expected_codebuild_project=document["codebuild_project"],
            expected_codebuild_build_arn=document["codebuild_build_arn"],
            expected_artifact_bucket="davdeploy-plans-654654474502",
            require_staged_artifacts=True,
        )


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (
            lambda document: document["manifest"]["pricing"].update(status="UNAVAILABLE"),
            "pricing evidence is unavailable",
        ),
        (
            lambda document: document["approval"].update(approved_manifest_sha256="d" * 64),
            "approval does not bind this exact manifest",
        ),
        (
            lambda document: document["execution_workspace"].update(version_id="other-version"),
            "workspace differs from its approved manifest",
        ),
        (
            lambda document: document["manifest"]["planning_boundary"].update(execution_allowed=False),
            "manifest does not permit execution",
        ),
        (
            lambda document: document["approval"].update(state="REVOKED"),
            "contract is invalid",
        ),
    ],
)
def test_rejects_missing_or_mismatched_apply_prerequisite(mutate, message):
    document = _request_document()
    mutate(document)
    if document["manifest"].get("pricing", {}).get("status") == "UNAVAILABLE":
        document["manifest_sha256"] = canonical_json_digest(document["manifest"])
        document["approval"]["approved_manifest_sha256"] = document["manifest_sha256"]
    if document["manifest"]["planning_boundary"].get("execution_allowed") is False:
        document["manifest_sha256"] = canonical_json_digest(document["manifest"])
        document["approval"]["approved_manifest_sha256"] = document["manifest_sha256"]

    with pytest.raises(NovaApplyContractError, match=message):
        _validate(document)


def test_rejects_legacy_v1_apply_policy_artifact_after_boundary_upgrade():
    document = _request_document()
    document["manifest"]["customer_apply_access"]["version"] = (
        "nova-apply-plan-scope.v1"
    )
    document["manifest_sha256"] = canonical_json_digest(document["manifest"])
    document["approval"]["approved_manifest_sha256"] = document["manifest_sha256"]

    with pytest.raises(NovaApplyContractError, match="permission scope is unavailable"):
        _validate(document)


def test_rejects_stale_actor_authorization():
    document = _request_document()
    now = datetime.now(UTC)
    document["authorization"]["checked_at"] = (now - timedelta(minutes=6)).isoformat()
    document["authorization"]["expires_at"] = (now + timedelta(minutes=1)).isoformat()

    with pytest.raises(NovaApplyContractError, match="authorization is stale or expired"):
        _validate(document, now=now)


def test_rejects_apply_without_tenant_scoped_remote_state():
    document = _request_document()
    document["manifest"].pop("remote_state")
    document["manifest_sha256"] = canonical_json_digest(document["manifest"])
    document["approval"]["approved_manifest_sha256"] = document["manifest_sha256"]

    with pytest.raises(NovaApplyContractError, match="requires tenant-scoped remote"):
        _validate(document)


def test_rejects_remote_state_scope_for_another_environment():
    document = _request_document()
    document["manifest"]["remote_state"]["scope_sha256"] = "0" * 64
    document["manifest_sha256"] = canonical_json_digest(document["manifest"])
    document["approval"]["approved_manifest_sha256"] = document["manifest_sha256"]

    with pytest.raises(NovaApplyContractError, match="scope does not match"):
        _validate(document)


def test_rejects_wrong_codebuild_run_identity():
    document = _request_document()

    with pytest.raises(NovaApplyContractError, match="run ID does not match"):
        validate_nova_apply_request(
            document,
            expected_run_id=str(uuid4()),
            expected_codebuild_project=document["codebuild_project"],
            expected_codebuild_build_arn=document["codebuild_build_arn"],
            expected_artifact_bucket="davdeploy-plans-654654474502",
        )


def test_rejects_coerced_artifact_sizes_and_unsafe_object_keys():
    document = _request_document()
    document["saved_plan"]["size_bytes"] = "512"
    with pytest.raises(NovaApplyContractError, match="contract is invalid"):
        _validate(document)

    document = _request_document()
    document["execution_workspace"]["key"] = "plans/nova-generated/../other/workspace.tar.gz"
    manifest = document["manifest"]
    manifest["execution_workspace"]["key"] = document["execution_workspace"]["key"]
    document["manifest_sha256"] = canonical_json_digest(manifest)
    document["approval"]["approved_manifest_sha256"] = document["manifest_sha256"]
    with pytest.raises(NovaApplyContractError, match="outside the fixed versioned bucket"):
        _validate(document)


def test_rejects_a_request_environment_the_approved_state_scope_does_not_commit_to():
    document = _request_document()
    document["tenant"]["environment_id"] = str(uuid4())

    with pytest.raises(NovaApplyContractError, match="scope does not match"):
        _validate(document)


def test_rejects_a_request_without_its_environment():
    document = _request_document()
    del document["tenant"]["environment_id"]

    with pytest.raises(NovaApplyContractError):
        _validate(document)
