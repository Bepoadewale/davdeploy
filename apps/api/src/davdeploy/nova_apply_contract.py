"""Strict contract for a future exact-plan Nova apply CodeBuild request.

This module validates authorization and artifact bindings only. It does not
start CodeBuild, request credentials, or execute Terraform. The apply project
must repeat live authorization immediately before invoking this boundary.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from urllib.parse import quote
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from davdeploy.generated_plan_artifacts import (
    GeneratedPlanArtifactError,
    S3GeneratedPlanArtifactStore,
    canonical_json_digest,
    has_complete_pricing_evidence,
    source_artifact_code_hash,
    validate_container_image_evidence,
    validate_static_site_evidence,
)
from davdeploy.generated_terraform_plan import MAX_EXECUTION_WORKSPACE_BYTES
from davdeploy.nova_apply_access import (
    MAX_SESSION_POLICY_BYTES,
    NOVA_APPLY_ACCESS_POLICY_VERSION,
)
from davdeploy.terraform_state import terraform_state_scope_digest

MAX_AUTHORIZATION_AGE = timedelta(minutes=5)


class StrictApplyModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class ApplyArtifactObject(StrictApplyModel):
    bucket: str = Field(min_length=3, max_length=255)
    key: str = Field(min_length=1, max_length=2048)
    version_id: str = Field(min_length=1, max_length=1024)
    size_bytes: int = Field(gt=0, le=128 * 1024 * 1024)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class ApplyWorkspaceObject(ApplyArtifactObject):
    size_bytes: int = Field(gt=0, le=MAX_EXECUTION_WORKSPACE_BYTES)


class ApplyTenantBinding(StrictApplyModel):
    organization_id: str = Field(min_length=1, max_length=160)
    project_id: str = Field(min_length=1, max_length=160)
    revision_id: str = Field(min_length=1, max_length=160)
    artifact_id: str = Field(min_length=1, max_length=160)
    source_plan_run_id: str
    # The revision target's environment, supplied by the trusted API. The
    # approved manifest commits to it through remote_state.scope_sha256.
    environment_id: str = Field(min_length=1, max_length=160)


class ApplyApprovalBinding(StrictApplyModel):
    approval_id: str = Field(min_length=1, max_length=160)
    state: Literal["APPROVED"]
    organization_id: str = Field(min_length=1, max_length=160)
    project_id: str = Field(min_length=1, max_length=160)
    revision_id: str = Field(min_length=1, max_length=160)
    artifact_id: str = Field(min_length=1, max_length=160)
    approved_manifest_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    approver_subject: str = Field(min_length=1, max_length=160)


class ApplyAuthorization(StrictApplyModel):
    subject: str = Field(min_length=1, max_length=160)
    policy_version: str = Field(min_length=1, max_length=100)
    checked_at: datetime
    expires_at: datetime


class NovaApplyRequest(StrictApplyModel):
    contract: Literal["davdeploy.nova-apply-request.v1"]
    run_id: str
    codebuild_project: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{1,254}$")
    codebuild_build_arn: str = Field(min_length=1, max_length=512)
    tenant: ApplyTenantBinding
    target_account_id: str = Field(pattern=r"^\d{12}$")
    region: str = Field(pattern=r"^[a-z]{2}(?:-[a-z0-9]+)+-\d$")
    manifest: dict[str, Any]
    manifest_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    approval: ApplyApprovalBinding
    saved_plan: ApplyArtifactObject
    execution_workspace: ApplyWorkspaceObject
    staged_saved_plan: ApplyArtifactObject | None = None
    staged_execution_workspace: ApplyWorkspaceObject | None = None
    authorization: ApplyAuthorization
    # Chosen with the teardown: keep the database's final snapshot (the
    # default), or delete the database without one. Only a teardown may discard.
    database_final_snapshot: Literal["RETAIN", "DISCARD"] = "RETAIN"


def destroy_only_manifest(manifest: dict[str, Any]) -> bool:
    """The approved plan only deletes: a teardown."""
    summary = manifest.get("summary") or {}
    return (
        isinstance(summary, dict)
        and summary.get("delete_count", 0) > 0
        and summary.get("create_count", 0) == 0
        and summary.get("update_count", 0) == 0
        and summary.get("replacement_count", 0) == 0
    )


class NovaApplyContractError(ValueError):
    """An apply request is stale, incomplete, or not bound to exact artifacts."""


def _require_discard_only_on_teardown(request: NovaApplyRequest) -> None:
    if request.database_final_snapshot == "DISCARD" and not destroy_only_manifest(request.manifest):
        raise NovaApplyContractError("only a teardown can discard the database's final snapshot")


def _validate_manifest_source_artifact(
    manifest: dict[str, Any], revision_id: str, digests: dict[str, Any]
) -> None:
    source_artifact = manifest.get("source_artifact")
    if manifest.get("manifest_version") == 23 and not isinstance(source_artifact, dict):
        raise NovaApplyContractError("approved Lambda source provenance is missing")
    if source_artifact is not None:
        try:
            source_artifact_code_hash(
                source_artifact,
                revision_id,
                digests.get("customer_revision_sha256"),
            )
        except GeneratedPlanArtifactError:
            raise NovaApplyContractError("approved Lambda source provenance is invalid") from None
    image = manifest.get("container_image")
    if (manifest.get("manifest_version") == 24) != isinstance(image, dict):
        raise NovaApplyContractError("approved container image provenance is missing")
    if image is not None:
        try:
            validate_container_image_evidence(
                image, revision_id, digests.get("customer_revision_sha256"),
                image.get("manifest_digest") if isinstance(image, dict) else None,
            )
        except GeneratedPlanArtifactError:
            raise NovaApplyContractError("approved container image provenance is invalid") from None
    _validate_manifest_static_site(manifest, revision_id, digests)


def _validate_manifest_static_site(manifest: dict[str, Any], revision_id: str, digests: dict[str, Any]) -> None:
    site = manifest.get("static_site")
    if (manifest.get("manifest_version") == 25) != isinstance(site, dict):
        raise NovaApplyContractError("approved static site provenance is missing")
    if site is not None:
        try:
            validate_static_site_evidence(
                site, revision_id, digests.get("customer_revision_sha256"),
                site.get("manifest_digest") if isinstance(site, dict) else None,
            )
        except GeneratedPlanArtifactError:
            raise NovaApplyContractError("approved static site provenance is invalid") from None


def validate_nova_apply_request(
    document: object,
    *,
    expected_run_id: str,
    expected_codebuild_project: str,
    expected_codebuild_build_arn: str,
    expected_artifact_bucket: str,
    now: datetime | None = None,
    require_staged_artifacts: bool = False,
) -> NovaApplyRequest:
    """Validate the only request shape an exact-plan apply worker may accept.

    The caller must obtain this document from the fixed, encrypted control-plane
    input path and revalidate live approval/authorization before running it.
    """
    try:
        request_json = json.dumps(
            document, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        request = NovaApplyRequest.model_validate_json(request_json, strict=True)
    except (ValidationError, TypeError, ValueError):
        raise NovaApplyContractError("Nova apply request contract is invalid") from None
    _require_discard_only_on_teardown(request)

    try:
        if str(UUID(request.run_id)) != request.run_id.lower():
            raise ValueError
        if str(UUID(expected_run_id)) != expected_run_id.lower():
            raise ValueError
    except (AttributeError, TypeError, ValueError):
        raise NovaApplyContractError("Nova apply run identity is invalid") from None
    if request.run_id != expected_run_id:
        raise NovaApplyContractError("Nova apply run ID does not match its fixed build")
    try:
        if str(UUID(request.tenant.source_plan_run_id)) != request.tenant.source_plan_run_id.lower():
            raise ValueError
    except (AttributeError, TypeError, ValueError):
        raise NovaApplyContractError("source plan run identity is invalid") from None
    if (
        request.codebuild_project != expected_codebuild_project
        or request.codebuild_build_arn != expected_codebuild_build_arn
    ):
        raise NovaApplyContractError("Nova apply build identity does not match its fixed project")
    project_match = re.fullmatch(
        r"arn:aws(?:-us-gov|-cn)?:codebuild:[a-z0-9-]+:\d{12}:build/([A-Za-z0-9_-]+):[A-Za-z0-9-]+",
        request.codebuild_build_arn,
    )
    if project_match is None or project_match.group(1) != expected_codebuild_project:
        raise NovaApplyContractError("Nova apply build ARN is invalid")
    if (
        not isinstance(expected_artifact_bucket, str)
        or not expected_artifact_bucket
        or request.saved_plan.bucket != expected_artifact_bucket
        or request.execution_workspace.bucket != expected_artifact_bucket
        or request.saved_plan.version_id == "null"
        or request.execution_workspace.version_id == "null"
        or not _safe_artifact_key(request.saved_plan.key)
        or not _safe_artifact_key(request.execution_workspace.key)
    ):
        raise NovaApplyContractError("Nova apply artifacts are outside the fixed versioned bucket")

    manifest = request.manifest
    if canonical_json_digest(manifest) != request.manifest_sha256:
        raise NovaApplyContractError("Nova apply manifest digest does not match")
    tenant = manifest.get("tenant")
    target = manifest.get("target")
    digests = manifest.get("digests")
    policy = manifest.get("policy")
    apply_access = manifest.get("customer_apply_access")
    boundary = manifest.get("planning_boundary")
    if (
        not isinstance(tenant, dict)
        or not isinstance(target, dict)
        or not isinstance(digests, dict)
        or not isinstance(policy, dict)
        or not isinstance(boundary, dict)
        or not isinstance(apply_access, dict)
    ):
        raise NovaApplyContractError("Nova apply manifest is incomplete")
    session_policy = apply_access.get("session_policy")
    session_policy_sha256 = apply_access.get("session_policy_sha256")
    if (
        apply_access.get("status") != "READY"
        or apply_access.get("version") != NOVA_APPLY_ACCESS_POLICY_VERSION
        or not isinstance(session_policy, dict)
        or session_policy.get("Version") != "2012-10-17"
        or not isinstance(session_policy.get("Statement"), list)
        or not isinstance(session_policy_sha256, str)
        or not re.fullmatch(r"[a-f0-9]{64}", session_policy_sha256)
        or len(json.dumps(session_policy, sort_keys=True, separators=(",", ":")).encode())
        > MAX_SESSION_POLICY_BYTES
        or hashlib.sha256(
            json.dumps(session_policy, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        != session_policy_sha256
    ):
        raise NovaApplyContractError("approved-plan apply permission scope is unavailable")
    if (
        tenant.get("organization_id") != request.tenant.organization_id
        or tenant.get("project_id") != request.tenant.project_id
        or tenant.get("revision_id") != request.tenant.revision_id
        or target.get("account_id") != request.target_account_id
        or target.get("region") != request.region
        or tenant.get("environment_id", request.tenant.environment_id) != request.tenant.environment_id
    ):
        raise NovaApplyContractError("Nova apply target or tenant does not match its manifest")
    _validate_manifest_source_artifact(manifest, request.tenant.revision_id, digests)
    remote_state = manifest.get("remote_state")
    if not isinstance(remote_state, dict) or set(remote_state) != {"state_id", "scope_sha256"}:
        raise NovaApplyContractError("Nova apply requires tenant-scoped remote Terraform state")
    try:
        state_id = remote_state["state_id"]
        if str(UUID(state_id)) != state_id.lower():
            raise ValueError
        expected_state_scope = terraform_state_scope_digest(
            organization_id=request.tenant.organization_id,
            project_id=request.tenant.project_id,
            environment_id=request.tenant.environment_id,
            target_account_id=request.target_account_id,
            region=request.region,
        )
    except (AttributeError, TypeError, ValueError):
        raise NovaApplyContractError("Nova apply remote state scope is invalid") from None
    if (
        not isinstance(remote_state.get("scope_sha256"), str)
        or remote_state.get("scope_sha256") != expected_state_scope
    ):
        raise NovaApplyContractError("Nova apply remote state scope does not match its tenant")
    if not has_complete_pricing_evidence(manifest):
        raise NovaApplyContractError("complete regional pricing evidence is unavailable")
    if boundary.get("approval_allowed") is not True or boundary.get("execution_allowed") is not True:
        raise NovaApplyContractError("Nova apply manifest does not permit execution")
    if (
        policy.get("human_approval_required") is not True
        or policy.get("verdict") not in {"REVIEW_REQUIRED", "ELIGIBLE_FOR_HUMAN_REVIEW"}
    ):
        raise NovaApplyContractError("Nova apply manifest policy is not eligible for approval")

    approval = request.approval
    if (
        approval.organization_id != request.tenant.organization_id
        or approval.project_id != request.tenant.project_id
        or approval.revision_id != request.tenant.revision_id
        or approval.artifact_id != request.tenant.artifact_id
        or approval.approved_manifest_sha256 != request.manifest_sha256
    ):
        raise NovaApplyContractError("Nova apply approval does not bind this exact manifest")

    plan_doc = manifest.get("artifact")
    workspace_doc = manifest.get("execution_workspace")
    if not isinstance(plan_doc, dict) or not isinstance(workspace_doc, dict):
        raise NovaApplyContractError("Nova apply manifest artifact references are incomplete")
    if not _artifact_matches(
        plan_doc, request.saved_plan, expected_sha256=digests.get("saved_plan_sha256")
    ):
        raise NovaApplyContractError("Nova apply saved plan differs from its approved manifest")
    if not _artifact_matches(
        workspace_doc,
        request.execution_workspace,
        expected_sha256=digests.get("workspace_sha256"),
    ):
        raise NovaApplyContractError("Nova apply workspace differs from its approved manifest")
    if (
        digests.get("saved_plan_sha256") != request.saved_plan.sha256
        or digests.get("workspace_sha256") != request.execution_workspace.sha256
    ):
        raise NovaApplyContractError("Nova apply artifact digest differs from its approved manifest")
    try:
        plan_build_arn = S3GeneratedPlanArtifactStore._build_arn_from_key(
            request.saved_plan.key
        )
        workspace_build_arn = S3GeneratedPlanArtifactStore._build_arn_from_key(
            request.execution_workspace.key
        )
        expected_plan_key = S3GeneratedPlanArtifactStore._key(
            request.tenant.organization_id,
            request.tenant.project_id,
            request.tenant.revision_id,
            request.tenant.source_plan_run_id,
            request.saved_plan.sha256,
            build_arn=plan_build_arn,
        )
        expected_workspace_key = S3GeneratedPlanArtifactStore._key(
            request.tenant.organization_id,
            request.tenant.project_id,
            request.tenant.revision_id,
            request.tenant.source_plan_run_id,
            request.execution_workspace.sha256,
            build_arn=workspace_build_arn,
            artifact_kind="workspace",
        )
    except (GeneratedPlanArtifactError, TypeError, ValueError):
        raise NovaApplyContractError("Nova apply artifact ownership path is invalid") from None
    if (
        request.saved_plan.key != expected_plan_key
        or request.execution_workspace.key != expected_workspace_key
        or plan_build_arn != workspace_build_arn
    ):
        raise NovaApplyContractError("Nova apply artifacts do not belong to this source plan")

    staged_plan = request.staged_saved_plan
    staged_workspace = request.staged_execution_workspace
    if require_staged_artifacts and (staged_plan is None or staged_workspace is None):
        raise NovaApplyContractError("Nova apply artifacts are not isolated to the active build")
    if staged_plan is not None or staged_workspace is not None:
        if staged_plan is None or staged_workspace is None:
            raise NovaApplyContractError("Nova apply staged artifact pair is incomplete")
        expected_staged_prefix = (
            "plans/nova-generated/apply-builds/"
            f"{quote(request.codebuild_build_arn, safe=':/-_')}/artifacts/{request.run_id}/"
        )
        if (
            staged_plan.bucket != expected_artifact_bucket
            or staged_workspace.bucket != expected_artifact_bucket
            or staged_plan.key != expected_staged_prefix + "saved.tfplan"
            or staged_workspace.key != expected_staged_prefix + "execution-workspace.tar.gz"
            or staged_plan.version_id == "null"
            or staged_workspace.version_id == "null"
            or staged_plan.sha256 != request.saved_plan.sha256
            or staged_workspace.sha256 != request.execution_workspace.sha256
            or staged_plan.size_bytes != request.saved_plan.size_bytes
            or staged_workspace.size_bytes != request.execution_workspace.size_bytes
        ):
            raise NovaApplyContractError("Nova apply staged artifact binding is invalid")

    current = now or datetime.now(UTC)
    if current.tzinfo is None:
        raise NovaApplyContractError("Nova apply validation time must include a timezone")
    checked_at = request.authorization.checked_at
    expires_at = request.authorization.expires_at
    if checked_at.tzinfo is None or expires_at.tzinfo is None:
        raise NovaApplyContractError("Nova apply authorization timestamps must include a timezone")
    checked_at = checked_at.astimezone(UTC)
    expires_at = expires_at.astimezone(UTC)
    current = current.astimezone(UTC)
    if (
        checked_at > current
        or current - checked_at > MAX_AUTHORIZATION_AGE
        or expires_at <= current
        or expires_at - checked_at > MAX_AUTHORIZATION_AGE
    ):
        raise NovaApplyContractError("Nova apply authorization is stale or expired")
    return request


def _artifact_matches(
    document: dict[str, Any], artifact: ApplyArtifactObject, *, expected_sha256: object
) -> bool:
    return (
        document.get("bucket") == artifact.bucket
        and document.get("key") == artifact.key
        and document.get("version_id") == artifact.version_id
        and document.get("size_bytes") == artifact.size_bytes
        and document.get("sha256", expected_sha256) == artifact.sha256
    )


def _safe_artifact_key(key: str) -> bool:
    return (
        key.startswith("plans/nova-generated/")
        and "\\" not in key
        and all(part not in {"", ".", ".."} for part in key.split("/"))
    )
