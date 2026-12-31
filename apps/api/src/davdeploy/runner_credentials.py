"""Credentials and inputs issued to the fixed CodeBuild plan and apply runners.

Each route authenticates the calling CodeBuild role, binds it to one durable plan or
apply run, re-checks the approval and target, records an audit event and returns a
short-lived credential whose wire shape is defined in ``credential_contracts``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBasicCredentials
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from davdeploy.connection_secrets import configured_connection_secret_store
from davdeploy.credential_contracts import (
    NOVA_APPLY_CREDENTIALS_CONTRACT,
    NOVA_PLAN_CREDENTIALS_CONTRACT,
    NovaApplyCredentials,
    NovaPlanCredentials,
    TerraformStateCredentials,
    temporary_aws_credentials,
)
from davdeploy.db import session
from davdeploy.domain import (
    NovaApplyCredentialRequest,
    NovaApplyInputRequest,
    NovaPlanCredentialRequest,
    TerraformStateCredentialRequest,
)
from davdeploy.generated_plan_artifacts import canonical_json_digest, has_complete_pricing_evidence
from davdeploy.integrations import StsAwsDiscovery
from davdeploy.models import (
    AuditEvent,
    CloudConnection,
    Environment,
    GeneratedPlanApplyRun,
    GeneratedPlanApproval,
    GeneratedPlanArtifact,
    GeneratedPlanRun,
    InfrastructurePlan,
    InfrastructurePlanDecisionRecord,
    InfrastructurePlanRevision,
    ProductUser,
    TerraformRemoteState,
    TerraformStateCredential,
)
from davdeploy.nova_apply_access import (
    MAX_SESSION_POLICY_BYTES,
    NOVA_APPLY_ACCESS_POLICY_VERSION,
    NOVA_APPLY_HEALTH_POLICY_VERSION,
    NovaApplyAccessPolicyError,
    blueprint_api_scope_statement,
    blueprint_health_session_policy,
)
from davdeploy.nova_apply_artifacts import NovaApplyArtifactError, stage_nova_apply_artifacts
from davdeploy.nova_apply_contract import NovaApplyContractError, validate_nova_apply_request
from davdeploy.nova_plan_access import NovaPlanAccessError, build_nova_plan_access_policy
from davdeploy.nova_plan_codebuild import NovaPlanBuildError, _validate_input_document
from davdeploy.nova_plan_dispatch import NovaPlanDispatchError, NovaPlanOnlyDispatcher
from davdeploy.service import plan_hash, revision_is_current
from davdeploy.terraform_state import (
    credential_matches,
    issue_terraform_state_credential,
    terraform_state_scope_digest,
    trusted_codebuild_build_id,
)

router = APIRouter()


def _no_store(document: Mapping[str, object]) -> JSONResponse:
    """Credential responses must never be cached by a client or proxy."""
    return JSONResponse(dict(document), headers={"Cache-Control": "no-store", "Pragma": "no-cache"})


def _require_state_environment(
    db: Session, environment_id: str, organization_id: str, project_id: str
) -> None:
    environment = db.get(Environment, environment_id)
    if (
        environment is None
        or environment.organization_id != organization_id
        or environment.project_id != project_id
    ):
        raise HTTPException(403, "Terraform state environment is outside the durable plan tenant")


def _build_matches_generated_plan_run(build: dict, run: GeneratedPlanRun, project: str) -> bool:
    environment = build.get("environment")
    environment_values = (
        environment.get("environmentVariables", []) if isinstance(environment, dict) else []
    )
    run_id = next(
        (
            item.get("value")
            for item in environment_values
            if isinstance(item, dict) and item.get("name") == "DAVDEPLOY_NOVA_PLAN_RUN_ID"
        ),
        None,
    )
    result_metadata = run.result_metadata if isinstance(run.result_metadata, dict) else {}
    return bool(
        run.state == "BUILD_STARTED"
        and run.codebuild_project == project
        and run.codebuild_build_id == build.get("id")
        and run.runner_run_id
        and build.get("projectName") == project
        and build.get("buildStatus") == "IN_PROGRESS"
        and run_id == run.runner_run_id
        and isinstance(build.get("arn"), str)
        and build.get("arn") == result_metadata.get("codebuild_build_arn")
    )


def _build_matches_generated_plan_apply_run(
    build: dict,
    apply_run: GeneratedPlanApplyRun,
    project: str,
    expected_service_role: str | None,
    *,
    stopping: bool = False,
    allow_stopped: bool = False,
) -> bool:
    """``stopping``: the failure is recorded but the build may still save its state
    (see apply_build_may_still_save_state). ``allow_stopped``: a state request, which a
    stopped build makes while it shuts down; credential issuance never allows it."""
    environment = build.get("environment")
    environment_values = (
        environment.get("environmentVariables", []) if isinstance(environment, dict) else []
    )
    run_id = next(
        (
            item.get("value")
            for item in environment_values
            if isinstance(item, dict) and item.get("name") == "DAVDEPLOY_NOVA_APPLY_RUN_ID"
        ),
        None,
    )
    return bool(
        (apply_run.state == "BUILD_STARTED" or stopping)
        and apply_run.codebuild_project == project
        and apply_run.codebuild_build_id == build.get("id")
        and isinstance(expected_service_role, str)
        and build.get("serviceRole") == expected_service_role
        and apply_run.runner_run_id
        and build.get("projectName") == project
        and build.get("buildStatus") in ({"IN_PROGRESS", "STOPPED"} if allow_stopped else {"IN_PROGRESS"})
        and run_id == apply_run.runner_run_id
        and isinstance(build.get("arn"), str)
        and build.get("arn") == apply_run.codebuild_build_arn
    )


def _require_current_approved_apply_run(
    db: Session, apply_run: GeneratedPlanApplyRun
) -> tuple[GeneratedPlanRun, InfrastructurePlanRevision]:
    # ``source_plan_run_id`` is the source plan's runner run id, which the
    # artifact and its stored objects carry; a retried request has a new one.
    source_run = db.scalar(
        select(GeneratedPlanRun).where(
            GeneratedPlanRun.organization_id == apply_run.organization_id,
            or_(
                GeneratedPlanRun.id == apply_run.source_plan_run_id,
                GeneratedPlanRun.runner_run_id == apply_run.source_plan_run_id,
            ),
        )
    )
    artifact = db.get(GeneratedPlanArtifact, apply_run.artifact_id)
    approval = db.get(GeneratedPlanApproval, apply_run.approval_id)
    revision = db.get(InfrastructurePlanRevision, apply_run.revision_id)
    plan = (
        db.get(InfrastructurePlan, revision.infrastructure_plan_id)
        if revision is not None
        else None
    )
    try:
        manifest_digest = canonical_json_digest(artifact.manifest) if artifact else None
    except (TypeError, ValueError):
        manifest_digest = None
    if (
        source_run is None
        or artifact is None
        or approval is None
        or revision is None
        or plan is None
        or source_run.organization_id != apply_run.organization_id
        or source_run.project_id != apply_run.project_id
        or source_run.revision_id != apply_run.revision_id
        # Either id names the same request (apply runs recorded before the
        # runner-id binding hold the request id); the artifact carries the
        # runner id its stored objects were written under.
        or artifact.run_id not in {source_run.id, source_run.runner_run_id}
        or artifact.organization_id != apply_run.organization_id
        or artifact.project_id != apply_run.project_id
        or artifact.revision_id != apply_run.revision_id
        or artifact.manifest_sha256 != apply_run.manifest_sha256
        or manifest_digest != apply_run.manifest_sha256
        or approval.artifact_id != artifact.id
        or approval.organization_id != apply_run.organization_id
        or approval.project_id != apply_run.project_id
        or approval.revision_id != apply_run.revision_id
        or approval.approved_manifest_sha256 != apply_run.manifest_sha256
        or approval.creator_subject != artifact.created_by_subject
        or plan.organization_id != apply_run.organization_id
        or plan.project_id != apply_run.project_id
        or not has_complete_pricing_evidence(artifact.manifest)
        or revision.state != "APPROVED"
        or revision.content_digest != artifact.manifest.get("digests", {}).get(
            "customer_revision_sha256"
        )
        or revision.content_digest != plan_hash(revision.content)
    ):
        raise HTTPException(403, "Approved exact-plan apply authorization is no longer valid")

    approver = db.scalar(
        select(ProductUser).where(
            ProductUser.organization_id == apply_run.organization_id,
            ProductUser.subject == approval.approver_subject,
        )
    )
    requester = db.scalar(
        select(ProductUser).where(
            ProductUser.organization_id == apply_run.organization_id,
            ProductUser.subject == apply_run.requester_subject,
        )
    )
    if not approver or approver.role != "administrator" or not requester or requester.role != "administrator":
        raise HTTPException(403, "Current workspace administrator authorization is required")

    latest = db.scalar(
        select(InfrastructurePlanRevision)
        .where(
            InfrastructurePlanRevision.infrastructure_plan_id == revision.infrastructure_plan_id,
            InfrastructurePlanRevision.organization_id == apply_run.organization_id,
        )
        .order_by(InfrastructurePlanRevision.revision_number.desc())
        .limit(1)
    )
    expiry = artifact.expires_at
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=UTC)
    if latest is None or not revision_is_current(db, revision) or expiry <= datetime.now(UTC):
        raise HTTPException(403, "Approved plan is stale or expired")
    revision_content = revision.content if isinstance(revision.content, dict) else {}
    target = revision_content.get("target") or {}
    target = target if isinstance(target, dict) else {}
    connection = db.get(CloudConnection, target.get("connection_id"))
    manifest_target = artifact.manifest.get("target")
    tenant = artifact.manifest.get("tenant")
    remote_state = artifact.manifest.get("remote_state")
    if (
        not isinstance(target, dict)
        or not isinstance(manifest_target, dict)
        or not isinstance(tenant, dict)
        or not isinstance(remote_state, dict)
        or tenant.get("organization_id") != apply_run.organization_id
        or tenant.get("project_id") != apply_run.project_id
        or tenant.get("revision_id") != apply_run.revision_id
        or not isinstance(target.get("environment_id"), str)
        or tenant.get("environment_id", target.get("environment_id")) != target.get("environment_id")
        or not connection
        or connection.organization_id != apply_run.organization_id
        or connection.provider != "aws"
        or connection.setup_state != "VERIFIED"
        or connection.account_id != artifact.target_account_id
        or target.get("account_id") != artifact.target_account_id
        or target.get("region") != artifact.region
        or manifest_target.get("account_id") != artifact.target_account_id
        or manifest_target.get("region") != artifact.region
    ):
        raise HTTPException(403, "Approved customer target is no longer verified")
    try:
        expected_state_scope = terraform_state_scope_digest(
            organization_id=apply_run.organization_id,
            project_id=apply_run.project_id,
            environment_id=target.get("environment_id"),
            target_account_id=artifact.target_account_id,
            region=artifact.region,
        )
    except ValueError:
        raise HTTPException(403, "Approved remote-state identity is invalid") from None
    if remote_state.get("scope_sha256") != expected_state_scope:
        raise HTTPException(403, "Approved remote-state scope no longer matches the workspace")
    return source_run, revision


# The longest an apply build needs either credential: the customer role's
# MaxSessionDuration (3600) caps the session, and the runner refuses to start a
# mutation unless both outlast its bounded apply.
NOVA_APPLY_SESSION_SECONDS = 3600
NOVA_HEALTH_SESSION_SECONDS = 900
TERRAFORM_STATE_CREDENTIAL_SECONDS = 3600


@router.post("/api/v1/terraform-state/credentials", include_in_schema=False)
def issue_terraform_state_credentials(
    body: TerraformStateCredentialRequest,
    request: Request,
    db: Session = Depends(session),
):
    """Issue an ephemeral state credential to the exact active fixed CodeBuild run."""
    if os.getenv("DAVDEPLOY_TERRAFORM_STATE_ENABLED", "false").lower() != "true":
        raise HTTPException(404, "Terraform remote state is not enabled")
    principal_arn = request.headers.get("x-davdeploy-bootstrap-principal")
    apply_enabled = (
        os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY", "false").lower() == "true"
    )
    apply_role = os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_ROLE_ARN")
    apply_project = os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_PROJECT", "")
    plan_role = os.getenv("DAVDEPLOY_NOVA_PLAN_ONLY_ROLE_ARN")
    plan_project = os.getenv("DAVDEPLOY_NOVA_PLAN_PROJECT", "")
    apply_build_id = (
        trusted_codebuild_build_id(principal_arn, apply_role, apply_project)
        if apply_enabled
        else None
    )
    plan_build_id = trusted_codebuild_build_id(principal_arn, plan_role, plan_project)
    if apply_build_id is not None:
        apply_run = db.scalar(
            select(GeneratedPlanApplyRun).where(
                GeneratedPlanApplyRun.runner_run_id == body.run_id
            )
        )
        if apply_run is None:
            raise HTTPException(403, "CodeBuild run is not bound to an exact-plan apply")
        expected_role = apply_role
        expected_project = apply_project
        build_id = apply_build_id
        if (
            apply_run.codebuild_build_id != build_id
            or apply_run.codebuild_project != expected_project
        ):
            raise HTTPException(403, "CodeBuild run is not bound to the exact-plan apply role")
        source_run, revision = _require_current_approved_apply_run(db, apply_run)
    else:
        if not plan_project or plan_build_id is None:
            raise HTTPException(403, "Terraform state bootstrap requires a trusted CodeBuild role")
        apply_run = None
        expected_role = plan_role
        expected_project = plan_project
        build_id = plan_build_id
        source_run = db.get(GeneratedPlanRun, body.run_id)
        if (
            source_run is None
            or source_run.codebuild_build_id != build_id
            or source_run.codebuild_project != expected_project
            or source_run.state != "BUILD_STARTED"
            or not source_run.runner_run_id
        ):
            raise HTTPException(403, "CodeBuild run is not bound to a durable DavDeploy plan request")
        revision = db.get(InfrastructurePlanRevision, source_run.revision_id)

    run = source_run
    try:
        response = boto3.client("codebuild").batch_get_builds(ids=[build_id])
    except (BotoCoreError, ClientError, TypeError, ValueError):
        raise HTTPException(503, "Could not verify the active plan build") from None
    builds = response.get("builds", []) if isinstance(response, dict) else []
    if len(builds) != 1 or not isinstance(builds[0], dict):
        raise HTTPException(403, "CodeBuild build identity could not be verified")
    active_build_matches = (
        _build_matches_generated_plan_apply_run(
            builds[0], apply_run, expected_project, expected_role
        )
        if apply_run is not None
        else _build_matches_generated_plan_run(builds[0], run, expected_project)
    )
    if not active_build_matches:
        raise HTTPException(403, "CodeBuild build is not the active trusted DavDeploy attempt")

    content = revision.content if revision and isinstance(revision.content, dict) else {}
    target = content.get("target") if isinstance(content, dict) else None
    request_document = run.request_document if isinstance(run.request_document, dict) else {}
    if not isinstance(target, dict):
        raise HTTPException(409, "Customer revision has no trusted target environment")
    environment_id = target.get("environment_id")
    account_id = target.get("account_id")
    region = target.get("region")
    if (
        not isinstance(account_id, str)
        or not isinstance(region, str)
        or account_id != request_document.get("target_account_id")
        or region != request_document.get("region")
        or not isinstance(environment_id, str)
    ):
        raise HTTPException(409, "Customer revision has no stable state environment binding")
    _require_state_environment(db, environment_id, run.organization_id, run.project_id)
    try:
        scope_sha256 = terraform_state_scope_digest(
            organization_id=run.organization_id,
            project_id=run.project_id,
            environment_id=environment_id,
            target_account_id=account_id,
            region=region,
        )
    except ValueError as error:
        raise HTTPException(409, str(error)) from error

    state_base_url = os.getenv("DAVDEPLOY_TERRAFORM_STATE_API_URL", "").rstrip("/")
    if not state_base_url.startswith("https://"):
        raise HTTPException(503, "Terraform state API URL is not configured")
    state = db.scalar(
        select(TerraformRemoteState).where(TerraformRemoteState.scope_sha256 == scope_sha256)
    )
    if state is None:
        state = TerraformRemoteState(
            scope_sha256=scope_sha256,
            organization_id=run.organization_id,
            project_id=run.project_id,
            environment_id=environment_id,
            target_account_id=account_id,
            region=region,
        )
        db.add(state)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            state = db.scalar(
                select(TerraformRemoteState).where(
                    TerraformRemoteState.scope_sha256 == scope_sha256
                )
            )
            if state is None:
                raise HTTPException(503, "Terraform state identity could not be reserved") from None

    issued, password_digest = issue_terraform_state_credential()
    expires_at = datetime.now(UTC) + timedelta(seconds=TERRAFORM_STATE_CREDENTIAL_SECONDS)
    build_arn = builds[0].get("arn")
    if not isinstance(principal_arn, str) or len(principal_arn) > 160:
        raise HTTPException(403, "Authenticated CodeBuild identity cannot be recorded safely")
    address = f"{state_base_url}/api/v1/terraform-state/{state.id}"
    document = TerraformStateCredentials(
        state_id=state.id,
        scope_sha256=scope_sha256,
        address=address,
        lock_address=f"{address}/lock",
        unlock_address=f"{address}/unlock",
        username=issued.username,
        password=issued.password,
        expires_at=expires_at.isoformat(),
    )
    db.add(
        TerraformStateCredential(
            username=issued.username,
            password_sha256=password_digest,
            state_id=state.id,
            run_id=run.id,
            apply_run_id=apply_run.id if apply_run is not None else None,
            codebuild_build_id=build_id,
            expires_at=expires_at,
        )
    )
    db.add(
        AuditEvent(
            organization_id=run.organization_id,
            actor_subject=principal_arn,
            action="terraform_state_credentials.issued",
            entity_type="generated_plan_apply_run" if apply_run else "generated_plan_run",
            entity_id=apply_run.id if apply_run else run.id,
            detail={
                "codebuild_build_arn": build_arn,
                "project_id": run.project_id,
                "revision_id": run.revision_id,
                "revision_sha256": run.revision_sha256,
                "state_id": state.id,
                "state_scope_sha256": scope_sha256,
                "target_account_id": account_id,
                "region": region,
            },
        )
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(503, "Terraform state credential could not be issued") from None

    return _no_store(document)


@router.post("/api/v1/nova-plan/credentials", include_in_schema=False)
def issue_nova_plan_role_credentials(
    body: NovaPlanCredentialRequest,
    request: Request,
    db: Session = Depends(session),
):
    """Issue exact proposal-scoped customer-role credentials to one live plan build."""
    if os.getenv("DAVDEPLOY_NOVA_PLAN_CREDENTIAL_BROKER_ENABLED", "false").lower() != "true":
        raise HTTPException(404, "Nova plan credential brokerage is not enabled")
    principal_arn = request.headers.get("x-davdeploy-bootstrap-principal")
    expected_role = os.getenv("DAVDEPLOY_NOVA_PLAN_ONLY_ROLE_ARN")
    project_name = os.getenv("DAVDEPLOY_NOVA_PLAN_PROJECT", "")
    build_id = trusted_codebuild_build_id(principal_arn, expected_role, project_name)
    if not project_name or build_id is None:
        raise HTTPException(403, "CodeBuild project is not the fixed plan-only project")

    run = db.get(GeneratedPlanRun, body.run_id)
    if (
        run is not None
        and run.codebuild_project == project_name
        and run.codebuild_build_id == build_id
        and run.state == "PREPARING"
        and run.preparation_phase == "STAGING_BUILD_INPUT"
        and run.runner_run_id
    ):
        raise HTTPException(
            425,
            "The exact build input is still being published; retry credential bootstrap",
        )
    if (
        run is None
        or run.state != "BUILD_STARTED"
        or run.codebuild_project != project_name
        or run.codebuild_build_id != build_id
        or not run.runner_run_id
        or not run.input_key
        or not run.input_version_id
        or not run.input_sha256
        or not run.proposal_sha256
        or not isinstance(run.request_document, dict)
        or canonical_json_digest(run.request_document) != run.request_sha256
    ):
        raise HTTPException(403, "CodeBuild run is not bound to a durable Nova plan request")
    try:
        build_response = boto3.client("codebuild").batch_get_builds(ids=[build_id])
    except (BotoCoreError, ClientError, TypeError, ValueError):
        raise HTTPException(503, "Could not verify the active Nova plan build") from None
    builds = build_response.get("builds", []) if isinstance(build_response, dict) else []
    if (
        len(builds) != 1
        or not isinstance(builds[0], dict)
        or builds[0].get("id") != build_id
        or not _build_matches_generated_plan_run(builds[0], run, project_name)
    ):
        raise HTTPException(403, "CodeBuild build is not the active trusted plan attempt")

    try:
        dispatcher = NovaPlanOnlyDispatcher.from_environment()
        if dispatcher is None:
            raise NovaPlanDispatchError("Nova plan input reader is disabled")
        build_arn = builds[0]["arn"]
        if (
            run.input_key != dispatcher.build_input_key(build_arn)
            or run.result_key != dispatcher.build_result_key(build_arn)
            or (run.result_metadata or {}).get("codebuild_build_arn") != build_arn
        ):
            raise NovaPlanDispatchError("durable artifacts do not match the active build")
        staged_input = dispatcher.read_staged_input_document(
            run.runner_run_id,
            run.input_key,
            run.input_version_id,
            run.input_sha256,
        )
        binding = _validate_input_document(staged_input, run.runner_run_id, project_name, build_arn)
    except (
        NovaPlanBuildError,
        NovaPlanDispatchError,
        BotoCoreError,
        ClientError,
        TypeError,
        ValueError,
    ):
        raise HTTPException(409, "Exact Nova plan input could not be verified") from None
    request_document = run.request_document
    if (
        staged_input.get("control_plane_run_id") != run.id
        or staged_input.get("request_document") != request_document
        or staged_input.get("request_sha256") != run.request_sha256
        or binding["control_plane_run_id"] != run.id
        or binding["proposal_sha256"] != run.proposal_sha256
        or binding["organization_id"] != run.organization_id
        or binding["project_id"] != run.project_id
        or binding["revision_id"] != run.revision_id
        or binding["revision_sha256"] != run.revision_sha256
        or binding["account_id"] != request_document.get("target_account_id")
        or binding["region"] != request_document.get("region")
        or request_document.get("runner_project") != project_name
        or request_document.get("connection_id") != binding["connection_id"]
        or request_document.get("plan_role_arn") != binding["plan_role_arn"]
    ):
        raise HTTPException(409, "Nova plan request bindings do not match this durable run")

    revision = db.get(InfrastructurePlanRevision, run.revision_id)
    plan = db.get(InfrastructurePlan, revision.infrastructure_plan_id) if revision else None
    connection = db.get(CloudConnection, binding["connection_id"])
    latest = (
        db.scalar(
            select(InfrastructurePlanRevision)
            .where(
                InfrastructurePlanRevision.infrastructure_plan_id == plan.id,
                InfrastructurePlanRevision.organization_id == run.organization_id,
            )
            .order_by(InfrastructurePlanRevision.revision_number.desc())
            .limit(1)
        )
        if plan
        else None
    )
    target = (revision.content or {}).get("target", {}) if revision else {}
    if (
        revision is None
        or plan is None
        or binding["plan_id"] != plan.id
        or connection is None
        or revision.organization_id != run.organization_id
        or revision.id != run.revision_id
        or revision.content_digest != run.revision_sha256
        or revision.content_digest != plan_hash(revision.content or {})
        or revision.state not in {"SUBMITTED", "APPROVED"}
        or latest is None
        or not revision_is_current(db, revision)
        or plan.organization_id != run.organization_id
        or plan.project_id != run.project_id
        or connection.organization_id != run.organization_id
        or connection.provider != "aws"
        or connection.setup_state != "VERIFIED"
        or connection.plan_role_setup_state != "PROFILE_VERIFIED"
        or connection.account_id != binding["account_id"]
        or connection.plan_role_arn != binding["plan_role_arn"]
        or not connection.external_id_secret_ref
        or target.get("connection_id") != connection.id
        or target.get("account_id") != binding["account_id"]
        or target.get("region") != binding["region"]
    ):
        raise HTTPException(409, "Customer plan role or immutable revision is no longer current")
    if revision.state == "APPROVED":
        decision = db.scalar(
            select(InfrastructurePlanDecisionRecord).where(
                InfrastructurePlanDecisionRecord.revision_id == revision.id,
                InfrastructurePlanDecisionRecord.organization_id == run.organization_id,
            )
        )
        if (
            decision is None
            or decision.decision != "APPROVED"
            or decision.approved_digest != revision.content_digest
        ):
            raise HTTPException(409, "Customer revision approval is no longer current")

    try:
        access_policy = build_nova_plan_access_policy(
            binding["proposal"], account_id=binding["account_id"], region=binding["region"]
        )
        external_id = configured_connection_secret_store().get_external_id(
            connection.external_id_secret_ref
        )
        role_profile = StsAwsDiscovery().verify_plan_role(
            connection.id,
            binding["plan_role_arn"],
            external_id,
            binding["region"],
        )
        if (
            role_profile.account_id != binding["account_id"]
            or role_profile.role_arn != binding["plan_role_arn"]
        ):
            raise PermissionError("customer plan role profile identity changed")
        assumed = boto3.client("sts").assume_role(
            RoleArn=binding["plan_role_arn"],
            RoleSessionName=f"davdeploy-nova-plan-{run.runner_run_id}",
            ExternalId=external_id,
            DurationSeconds=900,
            Policy=json.dumps(access_policy.document, sort_keys=True, separators=(",", ":")),
        )
        credentials = assumed.get("Credentials") if isinstance(assumed, dict) else None
        if not isinstance(credentials, dict):
            raise TypeError("temporary credentials are absent")
        session = boto3.Session(
            aws_access_key_id=credentials.get("AccessKeyId"),
            aws_secret_access_key=credentials.get("SecretAccessKey"),
            aws_session_token=credentials.get("SessionToken"),
        )
        identity = session.client("sts").get_caller_identity()
    except NovaPlanAccessError:
        raise HTTPException(
            403, "Nova proposal exceeds the fixed plan permission profile"
        ) from None
    except (BotoCoreError, ClientError, KeyError, OSError, RuntimeError, TypeError, ValueError):
        raise HTTPException(403, "The exact customer plan role could not be verified") from None
    expected_identity = (
        f"arn:aws:sts::{binding['account_id']}:assumed-role/"
        f"davdeployPlan-{connection.id}/davdeploy-nova-plan-{run.runner_run_id}"
    )
    if (
        not isinstance(identity, dict)
        or identity.get("Account") != binding["account_id"]
        or identity.get("Arn") != expected_identity
        or not isinstance(credentials.get("Expiration"), datetime)
        or credentials["Expiration"].tzinfo is None
    ):
        raise HTTPException(403, "Customer plan role identity did not match the durable run")
    try:
        issued_credentials = temporary_aws_credentials(credentials)
    except ValueError:
        raise HTTPException(403, "Customer plan role identity did not match the durable run") from None
    if not isinstance(principal_arn, str) or len(principal_arn) > 160:
        raise HTTPException(403, "Authenticated CodeBuild identity cannot be recorded safely")
    db.add(
        AuditEvent(
            organization_id=run.organization_id,
            actor_subject=principal_arn,
            action="nova_plan_credentials.issued",
            entity_type="generated_plan_run",
            entity_id=run.id,
            detail={
                "codebuild_build_arn": build_arn,
                "project_id": run.project_id,
                "revision_id": run.revision_id,
                "revision_sha256": run.revision_sha256,
                "proposal_sha256": run.proposal_sha256,
                "plan_role_arn": binding["plan_role_arn"],
                "account_id": binding["account_id"],
                "region": binding["region"],
                "policy_version": access_policy.version,
                "policy_sha256": access_policy.sha256,
                "plan_role_profile_version": role_profile.version,
                "plan_role_profile_sha256": role_profile.sha256,
            },
        )
    )
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Credential issuance could not be recorded safely") from None
    return _no_store(
        NovaPlanCredentials(
            contract=NOVA_PLAN_CREDENTIALS_CONTRACT,
            role_arn=binding["plan_role_arn"],
            account_id=binding["account_id"],
            region=binding["region"],
            policy_version=access_policy.version,
            policy_sha256=access_policy.sha256,
            plan_role_profile_version=role_profile.version,
            plan_role_profile_sha256=role_profile.sha256,
            credentials=issued_credentials,
        )
    )


def _credential_session(
    body: NovaApplyCredentialRequest,
    runner_run_id: str,
    session_policy: dict,
    encoded_session_policy: bytes,
    account_id: str,
    policy_version: str,
    policy_sha256: str,
) -> tuple[str, str, str, str]:
    """Session name, policy, version and digest: the approved apply scope, or gate 5's."""
    if body.purpose != "health":
        return (f"davdeploy-nova-apply-{runner_run_id}", encoded_session_policy.decode("utf-8"),
                policy_version, policy_sha256)
    # Gate 5: a separate session that can invoke only the one applied API.
    try:
        health_policy, health_sha256 = blueprint_health_session_policy(
            session_policy, account_id=account_id, api_id=body.api_id or ""
        )
    except NovaApplyAccessPolicyError:
        raise HTTPException(403, "Health probe scope is unavailable for this apply") from None
    return (f"davdeploy-nova-health-{runner_run_id}",
            json.dumps(health_policy, sort_keys=True, separators=(",", ":")),
            NOVA_APPLY_HEALTH_POLICY_VERSION, health_sha256)


def _verify_apply_role_profile(
    body: NovaApplyCredentialRequest, *, connection_id: str, role_arn: str, external_id: str,
    account_id: str, region: str, session_policy: dict,
) -> Any:
    """The apply session gets the role's full profile check before it is issued.

    A gate 5 session cannot exceed its own policy (invoke and read one API),
    whatever the role allows, so it skips the profile's throttled IAM
    simulations, which can outlast the client and the gateway; its identity
    and the API's tenant tag are still confirmed.
    """
    if body.purpose == "health":
        return None
    role_profile = StsAwsDiscovery().verify_apply_role(connection_id, role_arn, external_id, region, session_policy)
    if role_profile.account_id != account_id or role_profile.role_arn != role_arn:
        raise PermissionError("customer apply role profile identity changed")
    return role_profile


_BROKER_LOG = logging.getLogger("davdeploy.nova_apply_broker")


def _log_refusal(body: NovaApplyCredentialRequest, run_id: str, stage: str, error: Exception) -> None:
    """Operators see which step refused, and AWS's error code: never a message, a name or a credential."""
    code = error.response.get("Error", {}).get("Code") if isinstance(error, ClientError) else None
    safe_code = code if isinstance(code, str) and re.fullmatch(r"[A-Za-z.]{1,64}", code) else "-"
    _BROKER_LOG.warning(
        "nova apply credentials refused: run=%s purpose=%s stage=%s error=%s aws_code=%s",
        run_id, body.purpose, stage, type(error).__name__, safe_code,
    )


def _require_tenant_api(
    body: NovaApplyCredentialRequest, session: boto3.Session, region: str, apply_session_policy: dict
) -> None:
    """For gate 5, read the API with the health session itself: only the tenant's tagged API is readable."""
    if body.purpose != "health":
        return
    api_id = body.api_id or ""
    try:
        statement = blueprint_api_scope_statement(apply_session_policy)
        project_tag = statement["Condition"]["StringEqualsIfExists"]["aws:ResourceTag/DavDeployProject"]
    except (NovaApplyAccessPolicyError, KeyError, TypeError):
        raise ValueError("Health probe scope is unavailable for this apply") from None
    try:
        api = session.client("apigatewayv2", region_name=region).get_api(ApiId=api_id)
    except ClientError:
        raise ValueError("Health probe API is not this tenant's applied API") from None
    tags = api.get("Tags") if isinstance(api, dict) else None
    if not isinstance(tags, dict) or tags.get("DavDeployProject") != project_tag or api.get("ApiId") != api_id:
        raise ValueError("Health probe API is not this tenant's applied API")


@router.post("/api/v1/nova-apply/credentials", include_in_schema=False)
def issue_nova_apply_credentials(
    body: NovaApplyCredentialRequest,
    request: Request,
    db: Session = Depends(session),
):
    """Broker customer execution credentials to one currently approved exact-plan build."""
    if (
        os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_CREDENTIAL_BROKER_ENABLED", "false").lower()
        != "true"
        or os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY", "false").lower()
        != "true"
    ):
        raise HTTPException(404, "Nova exact-plan apply credential brokerage is not enabled")

    principal_arn = request.headers.get("x-davdeploy-bootstrap-principal")
    expected_role = os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_ROLE_ARN")
    project_name = os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_PROJECT", "")
    build_id = trusted_codebuild_build_id(principal_arn, expected_role, project_name)
    if not project_name or build_id is None:
        raise HTTPException(403, "CodeBuild project is not the fixed Nova exact-plan apply project")

    apply_run = db.scalar(
        select(GeneratedPlanApplyRun).where(
            GeneratedPlanApplyRun.runner_run_id == body.run_id
        )
    )
    if apply_run is None:
        raise HTTPException(403, "CodeBuild run is not bound to an exact-plan apply")
    if (
        apply_run.codebuild_build_id != build_id
        or apply_run.codebuild_project != project_name
    ):
        raise HTTPException(403, "CodeBuild run is not bound to the exact-plan apply role")

    _, revision = _require_current_approved_apply_run(db, apply_run)
    try:
        codebuild_response = boto3.client("codebuild").batch_get_builds(ids=[build_id])
    except (BotoCoreError, ClientError, TypeError, ValueError):
        raise HTTPException(503, "Could not verify the active Nova apply build") from None
    builds = codebuild_response.get("builds", []) if isinstance(codebuild_response, dict) else []
    if (
        len(builds) != 1
        or not isinstance(builds[0], dict)
        or not _build_matches_generated_plan_apply_run(
            builds[0], apply_run, project_name, expected_role
        )
    ):
        raise HTTPException(403, "CodeBuild build is not the active trusted Nova apply attempt")

    artifact = db.get(GeneratedPlanArtifact, apply_run.artifact_id)
    revision_content = revision.content if isinstance(revision.content, dict) else {}
    target = revision_content.get("target")
    target = target if isinstance(target, dict) else {}
    connection = db.get(CloudConnection, target.get("connection_id"))
    role_arn = (
        f"arn:aws:iam::{artifact.target_account_id}:role/davdeployNovaApply-{connection.id}"
        if artifact is not None and connection is not None
        else None
    )
    role_match = (
        re.fullmatch(r"arn:(aws(?:-[a-z]+)?):iam::([0-9]{12}):role/(.+)", role_arn)
        if isinstance(role_arn, str)
        else None
    )
    if (
        artifact is None
        or connection is None
        or connection.organization_id != apply_run.organization_id
        or connection.provider != "aws"
        or connection.setup_state != "VERIFIED"
        or connection.account_id != artifact.target_account_id
        or target.get("account_id") != artifact.target_account_id
        or target.get("region") != artifact.region
        or not connection.external_id_secret_ref
        or not isinstance(role_arn, str)
        or role_match is None
        or role_match.group(2) != artifact.target_account_id
        or role_match.group(3) != f"davdeployNovaApply-{connection.id}"
    ):
        raise HTTPException(403, "Verified customer execution role is unavailable for this target")

    apply_access = artifact.manifest.get("customer_apply_access")
    session_policy = apply_access.get("session_policy") if isinstance(apply_access, dict) else None
    policy_version = apply_access.get("version") if isinstance(apply_access, dict) else None
    policy_sha256 = (
        apply_access.get("session_policy_sha256") if isinstance(apply_access, dict) else None
    )
    try:
        encoded_session_policy = json.dumps(
            session_policy, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    except (TypeError, ValueError):
        encoded_session_policy = b""
    if (
        not isinstance(apply_access, dict)
        or apply_access.get("status") != "READY"
        or not isinstance(session_policy, dict)
        or policy_version != NOVA_APPLY_ACCESS_POLICY_VERSION
        or not isinstance(policy_sha256, str)
        or hashlib.sha256(encoded_session_policy).hexdigest() != policy_sha256
        or len(encoded_session_policy) > MAX_SESSION_POLICY_BYTES
    ):
        raise HTTPException(403, "Approved-plan apply permission scope is unavailable")

    approved_policy_sha256 = policy_sha256
    # The apply session spans the whole bounded apply; gate 5 needs minutes.
    session_seconds = NOVA_HEALTH_SESSION_SECONDS if body.purpose == "health" else NOVA_APPLY_SESSION_SECONDS
    role_session_name, assumed_policy, policy_version, policy_sha256 = _credential_session(
        body, apply_run.runner_run_id, session_policy, encoded_session_policy, artifact.target_account_id,
        policy_version, policy_sha256,
    )
    stage = "external-id"
    try:
        external_id = configured_connection_secret_store().get_external_id(
            connection.external_id_secret_ref
        )
        stage = "role-profile"
        role_profile = _verify_apply_role_profile(
            body, connection_id=connection.id, role_arn=role_arn, external_id=external_id,
            account_id=artifact.target_account_id, region=artifact.region, session_policy=session_policy,
        )
        stage = "assume-role"
        assumed = boto3.client("sts").assume_role(
            RoleArn=role_arn,
            RoleSessionName=role_session_name,
            ExternalId=external_id,
            DurationSeconds=session_seconds,
            Policy=assumed_policy,
        )
        credentials = assumed.get("Credentials") if isinstance(assumed, dict) else None
        if not isinstance(credentials, dict):
            raise TypeError("temporary credentials are absent")
        session = boto3.Session(
            aws_access_key_id=credentials.get("AccessKeyId"),
            aws_secret_access_key=credentials.get("SecretAccessKey"),
            aws_session_token=credentials.get("SessionToken"),
        )
        stage = "caller-identity"
        identity = session.client("sts").get_caller_identity()
        stage = "tenant-api"
        _require_tenant_api(body, session, artifact.region, session_policy)
    except (BotoCoreError, ClientError, OSError, RuntimeError, TypeError, ValueError) as error:
        _log_refusal(body, apply_run.id, stage, error)
        raise HTTPException(403, "The exact customer execution role could not be verified") from None

    expected_identity_arn = (
        f"arn:{role_match.group(1)}:sts::{artifact.target_account_id}:assumed-role/"
        f"{role_match.group(3)}/{role_session_name}"
    )
    expiration = credentials.get("Expiration")
    now = datetime.now(UTC)
    if (
        not isinstance(identity, dict)
        or identity.get("Account") != artifact.target_account_id
        or identity.get("Arn") != expected_identity_arn
        or not all(
            isinstance(credentials.get(field), str) and credentials[field]
            for field in ("AccessKeyId", "SecretAccessKey", "SessionToken")
        )
        or not isinstance(expiration, datetime)
        or expiration.tzinfo is None
        or expiration <= now
        # Never longer than the broker asked for (30 s of clock skew).
        or expiration > now + timedelta(seconds=session_seconds + 30)
    ):
        raise HTTPException(403, "Customer execution role identity did not match the approved target")
    try:
        issued_credentials = temporary_aws_credentials(credentials)
    except ValueError:
        raise HTTPException(
            403, "Customer execution role identity did not match the approved target"
        ) from None
    if not isinstance(principal_arn, str) or len(principal_arn) > 160:
        raise HTTPException(403, "Authenticated CodeBuild identity cannot be recorded safely")

    db.add(
        AuditEvent(
            organization_id=apply_run.organization_id,
            actor_subject=principal_arn,
            action="nova_apply_credentials.issued",
            entity_type="generated_plan_apply_run",
            entity_id=apply_run.id,
            detail={
                "codebuild_build_arn": builds[0].get("arn"),
                "project_id": apply_run.project_id,
                "revision_id": apply_run.revision_id,
                "revision_sha256": revision.content_digest,
                "manifest_sha256": apply_run.manifest_sha256,
                "account_id": artifact.target_account_id,
                "region": artifact.region,
                "execution_role_arn": role_arn,
                # A gate 5 session runs no profile check (see _verify_apply_role_profile).
                "role_profile_version": role_profile.version if role_profile else None,
                "role_profile_sha256": role_profile.sha256 if role_profile else None,
                "apply_session_policy_sha256": approved_policy_sha256,
                "purpose": body.purpose,
                **({"health_session_policy_sha256": policy_sha256, "api_id": body.api_id}
                   if body.purpose == "health" else {}),
            },
        )
    )
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Credential issuance could not be recorded safely") from None

    return _no_store(
        NovaApplyCredentials(
            contract=NOVA_APPLY_CREDENTIALS_CONTRACT,
            role_arn=role_arn,
            account_id=artifact.target_account_id,
            region=artifact.region,
            policy_version=policy_version,
            policy_sha256=policy_sha256,
            credentials=issued_credentials,
        )
    )


@router.post("/api/v1/nova-apply/input", include_in_schema=False)
def get_nova_apply_input(
    body: NovaApplyInputRequest,
    request: Request,
    db: Session = Depends(session),
):
    """Return a fresh immutable authorization contract to the exact active apply build."""
    if os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY", "false").lower() != "true":
        raise HTTPException(404, "Nova exact-plan apply runner is not enabled")
    principal_arn = request.headers.get("x-davdeploy-bootstrap-principal")
    expected_role = os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_ROLE_ARN")
    project_name = os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_PROJECT", "")
    build_id = trusted_codebuild_build_id(principal_arn, expected_role, project_name)
    if not project_name or build_id is None:
        raise HTTPException(403, "CodeBuild project is not the fixed Nova exact-plan apply project")

    apply_run = db.scalar(
        select(GeneratedPlanApplyRun).where(
            GeneratedPlanApplyRun.runner_run_id == body.run_id
        )
    )
    if (
        apply_run is None
        or apply_run.codebuild_build_id != build_id
        or apply_run.codebuild_project != project_name
    ):
        raise HTTPException(403, "CodeBuild run is not bound to the exact-plan apply role")
    _source_run, revision = _require_current_approved_apply_run(db, apply_run)

    try:
        codebuild_response = boto3.client("codebuild").batch_get_builds(ids=[build_id])
    except (BotoCoreError, ClientError, TypeError, ValueError):
        raise HTTPException(503, "Could not verify the active Nova apply build") from None
    builds = codebuild_response.get("builds", []) if isinstance(codebuild_response, dict) else []
    if (
        len(builds) != 1
        or not isinstance(builds[0], dict)
        or not _build_matches_generated_plan_apply_run(
            builds[0], apply_run, project_name, expected_role
        )
    ):
        raise HTTPException(403, "CodeBuild build is not the active trusted Nova apply attempt")

    artifact = db.get(GeneratedPlanArtifact, apply_run.artifact_id)
    approval = db.get(GeneratedPlanApproval, apply_run.approval_id)
    if artifact is None or approval is None:
        raise HTTPException(403, "Approved exact-plan artifacts are unavailable")
    request_document = apply_run.request_document
    try:
        request_digest = canonical_json_digest(request_document)
    except (TypeError, ValueError):
        request_digest = None
    if (
        not isinstance(request_document, dict)
        or request_digest != apply_run.request_sha256
        or request_document.get("organization_id") != apply_run.organization_id
        or request_document.get("project_id") != apply_run.project_id
        or request_document.get("revision_id") != apply_run.revision_id
        or request_document.get("source_plan_run_id") != apply_run.source_plan_run_id
        or request_document.get("artifact_id") != artifact.id
        or request_document.get("approval_id") != approval.id
        or request_document.get("manifest_sha256") != apply_run.manifest_sha256
        or request_document.get("revision_sha256") != revision.content_digest
        or request_document.get("target")
        != {"account_id": artifact.target_account_id, "region": artifact.region}
        or request_document.get("digests") != artifact.manifest.get("digests")
        or request_document.get("saved_plan")
        != {
            "bucket": artifact.artifact_bucket,
            "key": artifact.artifact_key,
            "version_id": artifact.artifact_version_id,
            "size_bytes": artifact.artifact_size_bytes,
            "sha256": artifact.saved_plan_sha256,
        }
        or request_document.get("execution_workspace")
        != {
            "bucket": artifact.workspace_artifact_bucket,
            "key": artifact.workspace_artifact_key,
            "version_id": artifact.workspace_artifact_version_id,
            "size_bytes": artifact.workspace_artifact_size_bytes,
            "sha256": artifact.workspace_sha256,
        }
        or request_document.get("requester_subject") != apply_run.requester_subject
        or request_document.get("database_final_snapshot", "RETAIN") not in {"RETAIN", "DISCARD"}
    ):
        raise HTTPException(409, "Durable apply request failed integrity validation")

    now = datetime.now(UTC)
    artifact_expiration = artifact.expires_at
    if artifact_expiration.tzinfo is None:
        artifact_expiration = artifact_expiration.replace(tzinfo=UTC)
    authorization_expires = min(now + timedelta(minutes=5), artifact_expiration)
    contract_document = {
        "contract": "davdeploy.nova-apply-request.v1",
        "run_id": apply_run.runner_run_id,
        "codebuild_project": project_name,
        "codebuild_build_arn": builds[0].get("arn"),
        "tenant": {
            "organization_id": apply_run.organization_id,
            "project_id": apply_run.project_id,
            "revision_id": apply_run.revision_id,
            "artifact_id": artifact.id,
            "source_plan_run_id": apply_run.source_plan_run_id,
            # Checked against the approved remote_state scope by the contract.
            "environment_id": (revision.content.get("target") or {}).get("environment_id"),
        },
        "target_account_id": artifact.target_account_id,
        "region": artifact.region,
        "manifest": artifact.manifest,
        "manifest_sha256": apply_run.manifest_sha256,
        "approval": {
            "approval_id": approval.id,
            "state": "APPROVED",
            "organization_id": approval.organization_id,
            "project_id": approval.project_id,
            "revision_id": approval.revision_id,
            "artifact_id": approval.artifact_id,
            "approved_manifest_sha256": approval.approved_manifest_sha256,
            "approver_subject": approval.approver_subject,
        },
        "saved_plan": {
            "bucket": artifact.artifact_bucket,
            "key": artifact.artifact_key,
            "version_id": artifact.artifact_version_id,
            "size_bytes": artifact.artifact_size_bytes,
            "sha256": artifact.saved_plan_sha256,
        },
        "execution_workspace": {
            "bucket": artifact.workspace_artifact_bucket,
            "key": artifact.workspace_artifact_key,
            "version_id": artifact.workspace_artifact_version_id,
            "size_bytes": artifact.workspace_artifact_size_bytes,
            "sha256": artifact.workspace_sha256,
        },
        "authorization": {
            "subject": approval.approver_subject,
            "policy_version": artifact.policy_version,
            "checked_at": now.isoformat(),
            "expires_at": authorization_expires.isoformat(),
        },
        "database_final_snapshot": request_document.get("database_final_snapshot", "RETAIN"),
    }
    artifact_bucket = os.getenv("DAVDEPLOY_NOVA_PLAN_ARTIFACT_BUCKET", "").strip()
    try:
        validated = validate_nova_apply_request(
            contract_document,
            expected_run_id=apply_run.runner_run_id,
            expected_codebuild_project=project_name,
            expected_codebuild_build_arn=builds[0].get("arn"),
            expected_artifact_bucket=artifact_bucket,
            now=now,
        )
    except NovaApplyContractError:
        raise HTTPException(409, "Approved exact-plan apply input failed validation") from None

    if not isinstance(principal_arn, str) or len(principal_arn) > 160:
        raise HTTPException(403, "Authenticated CodeBuild identity cannot be recorded safely")
    db.add(
        AuditEvent(
            organization_id=apply_run.organization_id,
            actor_subject=principal_arn,
            action="nova_apply_artifact_staging.requested",
            entity_type="generated_plan_apply_run",
            entity_id=apply_run.id,
            detail={
                "codebuild_build_arn": builds[0].get("arn"),
                "manifest_sha256": apply_run.manifest_sha256,
                "source_plan_run_id": apply_run.source_plan_run_id,
            },
        )
    )
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Apply artifact staging could not be recorded safely") from None

    artifact_owner = os.getenv("DAVDEPLOY_NOVA_APPLY_BUCKET_OWNER", "").strip()
    kms_key_arn = os.getenv("DAVDEPLOY_NOVA_APPLY_KMS_KEY_ARN", "").strip()
    try:
        staged_plan, staged_workspace = stage_nova_apply_artifacts(
            validated,
            s3_client=boto3.client("s3", region_name=artifact.region),
            expected_bucket_owner=artifact_owner,
            expected_kms_key_arn=kms_key_arn,
            # The approved objects carry the runner id they were written under.
            source_object_run_id=artifact.run_id,
        )
        contract_document["staged_saved_plan"] = staged_plan.model_dump(mode="json")
        contract_document["staged_execution_workspace"] = staged_workspace.model_dump(mode="json")
        validated = validate_nova_apply_request(
            contract_document,
            expected_run_id=apply_run.runner_run_id,
            expected_codebuild_project=project_name,
            expected_codebuild_build_arn=builds[0].get("arn"),
            expected_artifact_bucket=artifact_bucket,
            now=now,
            require_staged_artifacts=True,
        )
    except (NovaApplyArtifactError, NovaApplyContractError, BotoCoreError, ClientError):
        raise HTTPException(503, "Approved apply artifacts could not be isolated to this build") from None

    db.add(
        AuditEvent(
            organization_id=apply_run.organization_id,
            actor_subject=principal_arn,
            action="nova_apply_input.issued",
            entity_type="generated_plan_apply_run",
            entity_id=apply_run.id,
            detail={
                "codebuild_build_arn": builds[0].get("arn"),
                "project_id": apply_run.project_id,
                "revision_id": apply_run.revision_id,
                "manifest_sha256": apply_run.manifest_sha256,
                "request_sha256": apply_run.request_sha256,
                "account_id": artifact.target_account_id,
                "region": artifact.region,
            },
        )
    )
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Apply input issuance could not be recorded safely") from None
    return JSONResponse(
        validated.model_dump(mode="json"),
        headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
    )


APPLY_STOP_STATE_GRACE = timedelta(minutes=5)


def apply_build_may_still_save_state(apply_run: GeneratedPlanApplyRun, now: datetime | None = None) -> bool:
    """A stopped apply build is still shutting down and may save the state it changed.

    CodeBuild reports STOPPED at once, and the worker records the failure, while
    Terraform is still writing what it created and releasing its lock. Refusing
    that last write left the created resources outside the state, so the recovery
    plan tried to create them again. The build keeps its own exact credential for
    a short window after the failure is recorded.
    """
    if apply_run.state != "RECONCILIATION_REQUIRED" or apply_run.error_code != "APPLY_BUILD_FAILED":
        return False
    finished = apply_run.finished_at
    if finished is None:
        return False
    if finished.tzinfo is None:
        finished = finished.replace(tzinfo=UTC)
    return (now or datetime.now(UTC)) - finished <= APPLY_STOP_STATE_GRACE


def terraform_state_authorization(
    state_id: str,
    credentials: HTTPBasicCredentials | None,
    db: Session,
) -> tuple[TerraformStateCredential, GeneratedPlanRun]:
    if os.getenv("DAVDEPLOY_TERRAFORM_STATE_ENABLED", "false").lower() != "true":
        raise HTTPException(404, "Terraform remote state is not enabled")
    credential = (
        db.scalar(
            select(TerraformStateCredential).where(
                TerraformStateCredential.username == credentials.username
            )
        )
        if credentials
        else None
    )
    if (
        credentials is None
        or credential is None
        or credential.state_id != state_id
        or not credential_matches(
            credentials.password,
            credential.password_sha256,
            expires_at=credential.expires_at,
            revoked_at=credential.revoked_at,
        )
    ):
        raise HTTPException(
            401,
            "Valid short-lived Terraform state credentials are required",
            headers={"WWW-Authenticate": "Basic"},
        )
    run = db.get(GeneratedPlanRun, credential.run_id)
    if credential.apply_run_id:
        apply_run = db.get(GeneratedPlanApplyRun, credential.apply_run_id)
        if (
            os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY", "false").lower()
            != "true"
            or apply_run is None
            or apply_run.codebuild_build_id != credential.codebuild_build_id
            or apply_run.codebuild_project
            != os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_PROJECT")
        ):
            raise HTTPException(401, "Terraform apply state credentials are no longer active")
        self_run, _ = _require_current_approved_apply_run(db, apply_run)
        stopping = apply_build_may_still_save_state(apply_run)
        if run is None or self_run.id != run.id or (apply_run.state != "BUILD_STARTED" and not stopping):
            raise HTTPException(401, "Terraform apply state credentials are no longer active")
        expected_role = os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_ROLE_ARN")
        expected_project = apply_run.codebuild_project
    else:
        apply_run = None
        stopping = False
        if (
            run is None
            or run.state != "BUILD_STARTED"
            or run.codebuild_build_id != credential.codebuild_build_id
            or run.codebuild_project != os.getenv("DAVDEPLOY_NOVA_PLAN_PROJECT")
        ):
            raise HTTPException(401, "Terraform state credentials are no longer active")
        expected_role = None
        expected_project = run.codebuild_project
    try:
        response = boto3.client("codebuild").batch_get_builds(ids=[credential.codebuild_build_id])
    except (BotoCoreError, ClientError, TypeError, ValueError):
        raise HTTPException(503, "Could not verify the active plan build") from None
    builds = response.get("builds", []) if isinstance(response, dict) else []
    if (
        len(builds) != 1
        or not isinstance(builds[0], dict)
        or builds[0].get("id") != credential.codebuild_build_id
        or builds[0].get("projectName") != expected_project
        # A stopped apply build is still shutting down: CodeBuild says STOPPED at
        # once, before or after the worker records the failure.
        or builds[0].get("buildStatus") not in (
            {"IN_PROGRESS", "STOPPED"} if apply_run is not None else {"IN_PROGRESS"}
        )
    ):
        raise HTTPException(401, "Terraform state credentials are no longer active")
    if apply_run is not None:
        if not _build_matches_generated_plan_apply_run(
            builds[0], apply_run, expected_project, expected_role, stopping=stopping, allow_stopped=True
        ):
            raise HTTPException(401, "Terraform apply state credentials are no longer active")
    elif not _build_matches_generated_plan_run(builds[0], run, expected_project):
        raise HTTPException(401, "Terraform state credentials are no longer active")
    return credential, run
