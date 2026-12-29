"""Deploy on push: a GitHub push packages its commit, plans it, and deploys it.

A workspace administrator turns it on for a project and adds the one webhook it
returns to the repository. Each push to the deployed branch packages that exact
commit and plans it against the deployed revision. When the administrator gave a
standing approval, a plan that only replaces the image or the settings is approved
under it and applied; every other plan waits for a person, as any plan does.

Each step runs in the worker (:meth:`PushDeploys.advance`), on the same wake-ups as
the builds it waits for; every step is a call any administrator could make.
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select

from davdeploy.integrations import verify_github_webhook_signature
from davdeploy.models import (
    AuditEvent,
    CloudExecutionRun,
    GeneratedPlanApplyRun,
    GeneratedPlanArtifact,
    GeneratedPlanRun,
    InfrastructurePlanRevision,
    ProductUser,
    Project,
    ProjectPushDeploy,
    PushDeployment,
)
from davdeploy.security import Principal

ACTIVE_STATES = ("RECEIVED", "PACKAGING", "PLANNING", "APPLYING")
# A push not finished in this time stops; the next push starts again.
PUSH_DEPLOY_TIMEOUT = timedelta(hours=3)
PUSH_WEBHOOK_MAX_BODY_BYTES = 1_000_000
_HOOK_ID = re.compile(r"[a-f0-9]{32}")
_COMMIT = re.compile(r"[a-f0-9]{40}")
_GITHUB_REPOSITORY = re.compile(r"https://github\.com/([A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}?)(?:\.git)?/?")

_REPLACE = frozenset({("delete", "create"), ("create", "delete")})
_UPDATE = frozenset({("update",)})
# The resources a new build or new settings change, and how. Anything else (a new or
# removed resource, or a change to any other resource) needs a person's approval.
IMAGE_OR_SETTINGS_CHANGES: dict[str, frozenset[tuple[str, ...]]] = {
    # The function's code and environment.
    "aws_lambda_function": _UPDATE,
    # The container service's image and environment; a worker's task definition and service.
    "aws_ecs_express_gateway_service": _UPDATE,
    "aws_ecs_task_definition": _REPLACE | _UPDATE,
    "aws_ecs_service": _UPDATE,
    # The virtual machine's launch template (its image and settings) and its instance.
    "aws_launch_template": _UPDATE,
    "aws_instance": _UPDATE | _REPLACE,
    # The static website's distribution names the site's digest.
    "aws_cloudfront_distribution": _UPDATE,
    # The image push and the Kubernetes workload step, replaced for a new digest or settings.
    "terraform_data": _REPLACE | _UPDATE,
}
_UNCHANGED = frozenset({("no-op",), ("read",)})
# A plan request may differ from the deployed one only in its build and its settings.
_BUILD_OR_SETTINGS_KEYS = frozenset({"source_artifact_run_id", "app_settings", "rollback_of_apply_run_id"})
_PACKAGING_DONE = "ARTIFACT_READY"
_FAILED_APPLY_STATES = frozenset({"FAILED", "RECONCILIATION_REQUIRED"})


class PushDeployError(ValueError):
    """A push or a deploy-on-push setting that cannot be used."""


def github_repository(repository_url: str | None) -> str | None:
    """``owner/name`` for a github.com repository URL, else None."""
    found = _GITHUB_REPOSITORY.fullmatch(repository_url or "")
    return found[1].lower() if found else None


def image_or_settings_only(change_actions: Any) -> str | None:
    """None when every change only carries a new build or new settings; else why not."""
    if not isinstance(change_actions, list):
        return "the plan has no record of its resource changes"
    for item in change_actions:
        if not isinstance(item, dict):
            return "the plan's resource changes are unreadable"
        actions = tuple(item.get("actions") or ())
        if actions in _UNCHANGED:
            continue
        if actions not in IMAGE_OR_SETTINGS_CHANGES.get(str(item.get("resource_type")), frozenset()):
            return f"{item.get('address')} would {'/'.join(actions) or 'change'}"
    return None


def same_infrastructure_request(new: Any, deployed: Any) -> bool:
    """Whether two plan requests differ only in their build and settings."""
    if not isinstance(new, dict) or not isinstance(deployed, dict):
        return False

    def kept(document: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in document.items() if key not in _BUILD_OR_SETTINGS_KEYS}

    return kept(new) == kept(deployed)


def push_event(event: str, body: bytes) -> tuple[str, str, str] | None:
    """(repository, branch, commit) of a push of a branch; None for anything else.

    A deleted branch or a tag is not deployed.
    """
    if event != "push":
        return None
    try:
        payload = json.loads(body.decode() or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PushDeployError("the push payload is not JSON") from error
    if not isinstance(payload, dict) or payload.get("deleted") is True:
        return None
    ref = payload.get("ref")
    commit = payload.get("after")
    repository = (payload.get("repository") or {}).get("full_name")
    if not isinstance(ref, str) or not ref.startswith("refs/heads/"):
        return None
    if not isinstance(commit, str) or not _COMMIT.fullmatch(commit) or not isinstance(repository, str):
        raise PushDeployError("the push names no commit or repository")
    return repository.lower(), ref.removeprefix("refs/heads/"), commit


class PushDeploys:
    """Deploy on push for one :class:`~davdeploy.service.ProductService`."""

    def __init__(self, service: Any) -> None:
        self.service = service
        self.db = service.db

    # The administrator's setting.

    def configure(self, principal: Principal, project_id: str, *, auto_apply: bool,
                  rotate_secret: bool = False) -> dict[str, Any]:
        """Turn deploy on push on (or change its standing approval); the secret is shown only when issued."""
        if principal.role != "administrator":
            raise PermissionError("only a workspace administrator can set deploy on push")
        project = self.service._project(principal, project_id)
        if github_repository(project.repository_url) is None:
            raise PushDeployError("deploy on push needs the project's GitHub repository")
        record = self.db.get(ProjectPushDeploy, project.id)
        secret = None
        if record is None or rotate_secret:
            secret = secrets.token_hex(32)
            reference = self.service.connection_secrets.put_push_webhook_secret(
                principal.organization_id, project.id, secret)
            if record is None:
                record = ProjectPushDeploy(project_id=project.id, organization_id=principal.organization_id,
                                           hook_id=secrets.token_hex(16), secret_ref=reference,
                                           updated_by_subject=principal.subject)
                self.db.add(record)
            else:
                record.hook_id, record.secret_ref = secrets.token_hex(16), reference
        record.auto_apply = auto_apply
        record.approver_subject = principal.subject if auto_apply else None
        record.approved_at = datetime.now(UTC) if auto_apply else None
        record.updated_by_subject = principal.subject
        self.service.audit(principal, "project.push_deploy_set", "project", project.id,
                           {"auto_apply": auto_apply, "secret_issued": secret is not None})
        self.db.commit()
        return {**self.status(principal, project.id), **({"secret": secret} if secret else {})}

    def disable(self, principal: Principal, project_id: str) -> dict[str, Any]:
        if principal.role != "administrator":
            raise PermissionError("only a workspace administrator can set deploy on push")
        project = self.service._project(principal, project_id)
        record = self.db.get(ProjectPushDeploy, project.id)
        if record is not None:
            self.db.delete(record)
            self.service.audit(principal, "project.push_deploy_removed", "project", project.id, {})
            self.db.commit()
        return self.status(principal, project.id)

    def status(self, principal: Principal, project_id: str) -> dict[str, Any]:
        project = self.service._project(principal, project_id)
        record = self.db.get(ProjectPushDeploy, project.id)
        pushes = self.db.scalars(
            select(PushDeployment)
            .where(PushDeployment.project_id == project.id,
                   PushDeployment.organization_id == principal.organization_id)
            .order_by(PushDeployment.created_at.desc()).limit(10)
        ).all()
        return {
            "enabled": record is not None,
            "repository": github_repository(project.repository_url),
            "payload_url": self._payload_url(record) if record else None,
            "content_type": "application/json",
            "events": ["push"],
            "auto_apply": bool(record and record.auto_apply),
            "approver_subject": record.approver_subject if record else None,
            "approved_at": record.approved_at.isoformat() if record and record.approved_at else None,
            "pushes": [self._push_view(push) for push in pushes],
        }

    @staticmethod
    def _payload_url(record: ProjectPushDeploy) -> str:
        import os

        base = os.getenv("DAVDEPLOY_PUBLIC_API_URL", "").rstrip("/")
        return f"{base}/api/v1/push-webhooks/{record.hook_id}"

    @staticmethod
    def _push_view(push: PushDeployment) -> dict[str, Any]:
        return {
            "id": push.id, "commit": push.commit_sha, "state": push.state, "detail": push.detail,
            "plan_run_id": push.plan_run_id, "artifact_id": push.artifact_id, "apply_run_id": push.apply_run_id,
            "created_at": push.created_at.isoformat() if push.created_at else None,
            "updated_at": push.updated_at.isoformat() if push.updated_at else None,
        }

    # The webhook.

    def receive(self, hook_id: str, *, event: str, delivery_id: str, signature: str, body: bytes) -> dict[str, Any]:
        """Record a signed push of the deployed branch; the worker takes it from there."""
        if len(body) > PUSH_WEBHOOK_MAX_BODY_BYTES:
            raise PushDeployError("the push payload is too large")
        record = self.db.scalar(select(ProjectPushDeploy).where(ProjectPushDeploy.hook_id == hook_id)) \
            if _HOOK_ID.fullmatch(hook_id or "") else None
        # One answer for an unknown hook and a bad signature: neither says which it was.
        secret = self.service.connection_secrets.get_external_id(record.secret_ref) if record else ""
        if record is None or not verify_github_webhook_signature(secret, body, signature):
            raise PermissionError("the webhook signature is invalid")
        if event == "ping":
            return {"status": "PONG"}
        if not re.fullmatch(r"[A-Za-z0-9-]{1,80}", delivery_id or ""):
            raise PushDeployError("the delivery has no ID")
        pushed = push_event(event, body)
        project = self.db.get(Project, record.project_id)
        if pushed is None or project is None:
            return {"status": "IGNORED"}
        repository, branch, commit = pushed
        if repository != github_repository(project.repository_url):
            return {"status": "IGNORED", "reason": "another repository"}
        deployed = self._deployed(record.organization_id, project.id)
        revision = self.db.get(InfrastructurePlanRevision, deployed.revision_id) if deployed else None
        application = ((revision.content or {}).get("application_analysis") or {}) if revision else {}
        if revision is not None and application.get("branch") != branch:
            return {"status": "IGNORED", "reason": "another branch"}
        existing = self.db.scalar(select(PushDeployment).where(PushDeployment.delivery_id == delivery_id))
        if existing is not None:
            return {"status": "DUPLICATE", "push_id": existing.id}
        push = PushDeployment(organization_id=record.organization_id, project_id=project.id,
                              delivery_id=delivery_id, commit_sha=commit, state="RECEIVED")
        if revision is None:
            push.state, push.detail = "FAILED", "Deploy this project once before deploying on push."
        self.db.add(push)
        self.db.add(AuditEvent(organization_id=record.organization_id, actor_subject="github-push",
                               action="project.push_received", entity_type="project", entity_id=project.id,
                               detail={"commit": commit, "branch": branch, "delivery_id": delivery_id}))
        self.db.commit()
        if push.state == "RECEIVED":
            self.service._wake_worker("push_deployment", push.id)
        return {"status": "ACCEPTED", "push_id": push.id, "state": push.state}

    # The worker.

    def advance_next(self) -> bool:
        """Move one push on by a step; the worker calls this. False when none could move."""
        pushes = self.db.scalars(
            select(PushDeployment).where(PushDeployment.state.in_(ACTIVE_STATES))
            .order_by(PushDeployment.updated_at).limit(20).with_for_update(skip_locked=True)
        ).all()
        for push in pushes:
            if self.advance(push):
                return True
        return False

    def advance(self, push: PushDeployment) -> bool:
        """One step of one push; True when its state changed."""
        before = push.state
        try:
            self._step(push)
        except (PermissionError, ValueError, KeyError) as error:
            self.db.rollback()
            push = self.db.get(PushDeployment, push.id)
            push.state, push.detail = "FAILED", str(error)[:500]
        if push.state == before and _aware(push.created_at) < datetime.now(UTC) - PUSH_DEPLOY_TIMEOUT:
            push.state, push.detail = "FAILED", "The push did not finish within three hours."
        changed = push.state != before
        if changed:
            self.db.add(AuditEvent(organization_id=push.organization_id, actor_subject="github-push",
                                   action="project.push_" + push.state.lower(), entity_type="project",
                                   entity_id=push.project_id,
                                   detail={"push_id": push.id, "commit": push.commit_sha, "detail": push.detail}))
        self.db.commit()
        return changed

    def _step(self, push: PushDeployment) -> None:
        record = self.db.get(ProjectPushDeploy, push.project_id)
        if record is None:
            push.state, push.detail = "FAILED", "Deploy on push was turned off."
            return
        # The database orders the pushes itself: a timestamp read back through the Aurora Data
        # API can lose precision, and a push must never look older than its own row.
        newest = self.db.scalar(
            select(PushDeployment.id).where(
                PushDeployment.project_id == push.project_id, PushDeployment.state != "FAILED")
            .order_by(PushDeployment.created_at.desc(), PushDeployment.id.desc()).limit(1))
        if newest not in (None, push.id) and push.state in ("RECEIVED", "PACKAGING", "PLANNING"):
            push.state, push.detail = "SUPERSEDED", "A later push replaced this one."
            return
        principal = self._acting_principal(record)
        step = {"RECEIVED": self._package, "PACKAGING": self._plan, "PLANNING": self._deploy,
                "APPLYING": self._finish}[push.state]
        step(push, record, principal)

    def _acting_principal(self, record: ProjectPushDeploy) -> Principal:
        """The administrator who set deploy on push, still an administrator of this workspace."""
        subject = record.approver_subject or record.updated_by_subject
        member = self.db.scalar(select(ProductUser).where(
            ProductUser.subject == subject, ProductUser.organization_id == record.organization_id))
        if member is None or member.role != "administrator":
            raise PermissionError("the administrator who set deploy on push is no longer an administrator; "
                                  "an administrator must set it again")
        return Principal(member.subject, member.organization_id, "administrator")

    def _deployed(self, organization_id: str, project_id: str) -> GeneratedPlanApplyRun | None:
        """The project's newest deploy, while it is healthy and not torn down."""
        latest = self.db.scalar(
            select(GeneratedPlanApplyRun)
            .where(GeneratedPlanApplyRun.project_id == project_id,
                   GeneratedPlanApplyRun.organization_id == organization_id)
            .order_by(GeneratedPlanApplyRun.created_at.desc()).limit(1))
        return latest if latest is not None and latest.state == "APPLIED_HEALTHY" else None

    def _package(self, push: PushDeployment, record: ProjectPushDeploy, principal: Principal) -> None:
        deployed = self._deployed(push.organization_id, push.project_id)
        if deployed is None:
            raise PushDeployError("the project has no healthy deploy to update; deploy it once first")
        revision = self.db.get(InfrastructurePlanRevision, deployed.revision_id)
        target = (revision.content or {}).get("target") or {}
        run = self.service.create_cloud_execution_run_for_revision(
            principal, revision.id, content_digest=revision.content_digest, terraform_render_id=None,
            preflight_id=None, terraform_plan_review_id=None, expected_account_id=target.get("account_id"),
            expected_region=target.get("region"), mode="AUTHENTICATED_SERVERLESS_CERTIFICATION",
            confirmation=None, serverless_operation="build-artifact", source_commit=push.commit_sha,
            _source_commit_from_verified_push=True)
        self.service.queue_cloud_execution_run(principal, run["id"], revision.content_digest,
                                               "RUN_SERVERLESS_CERTIFICATION_PHASE")
        push.revision_id, push.packaging_run_id, push.state = revision.id, run["id"], "PACKAGING"
        push.detail = "Packaging the commit."

    def _plan(self, push: PushDeployment, record: ProjectPushDeploy, principal: Principal) -> None:
        state = self._packaging_state(push.packaging_run_id)
        if state is None or state.startswith("BLOCKED") or state == "FAILED":
            raise PushDeployError("packaging the commit failed; see the build on the plan page")
        if state != _PACKAGING_DONE:
            return
        revision = self.db.get(InfrastructurePlanRevision, push.revision_id)
        view = self.service.request_generated_plan_run(
            principal, revision.id, revision.content_digest, f"push-{push.id}",
            pinned={"source_artifact_run_id": push.packaging_run_id})
        push.plan_run_id, push.state, push.detail = view["id"], "PLANNING", "Planning the new build."

    def _packaging_state(self, run_id: str | None) -> str | None:
        packaging = self.db.get(CloudExecutionRun, run_id) if run_id else None
        return packaging.state if packaging is not None else None

    def _deploy(self, push: PushDeployment, record: ProjectPushDeploy, principal: Principal) -> None:
        run = self.db.get(GeneratedPlanRun, push.plan_run_id)
        artifact_id = ((run.result_metadata or {}).get("artifact_id")) if run else None
        artifact = self.db.get(GeneratedPlanArtifact, artifact_id) if artifact_id else None
        if artifact is None:
            if run is None or run.state == "FAILED" or run.state.startswith("BLOCKED"):
                raise PushDeployError("planning the new build failed; see the plan page")
            if run.state == "RECONCILIATION_REQUIRED":
                # Finished, but its result was refused: it will never become a plan.
                raise PushDeployError("the new build's plan could not be verified; see the plan page")
            return
        push.artifact_id = artifact.id
        reason = self._needs_a_person(push, run, artifact, record)
        if reason is not None:
            push.state, push.detail = "AWAITING_APPROVAL", reason
            return
        preflight = self.service._permission_preflight_view(artifact)
        if preflight is None or preflight["status"] not in ("PASSED", "QUEUED", "RUNNING"):
            self.service.queue_generated_plan_permission_preflight(principal, artifact.id)
            return
        if preflight["status"] != "PASSED":
            return
        self.service.approve_generated_plan_artifact(principal, artifact.id, artifact.manifest_sha256)
        self.service.audit(principal, "generated_plan.standing_approval_used", "generated_plan_artifact",
                           artifact.id, {"push_id": push.id, "commit": push.commit_sha,
                                         "approved_at": record.approved_at.isoformat() if record.approved_at
                                         else None})
        view = self.service.create_generated_plan_apply_run(
            principal, artifact.id, artifact.manifest_sha256, f"push-{push.id}")
        push.apply_run_id, push.state = view["id"], "APPLYING"
        push.detail = "Deploying under the standing approval: the plan only replaces the image or settings."

    def _needs_a_person(self, push: PushDeployment, run: GeneratedPlanRun, artifact: GeneratedPlanArtifact,
                        record: ProjectPushDeploy) -> str | None:
        """Why this plan waits for a person, or None when the standing approval covers it."""
        if not record.auto_apply:
            return "Planned; deploy on push waits for an administrator's approval."
        deployed = self._deployed(push.organization_id, push.project_id)
        deployed_artifact = self.db.get(GeneratedPlanArtifact, deployed.artifact_id) \
            if deployed and deployed.artifact_id else None
        deployed_run = self.service._artifact_source_run(deployed_artifact) if deployed_artifact else None
        if deployed_run is None or not same_infrastructure_request(run.request_document,
                                                                   deployed_run.request_document):
            return ("Waiting for approval: the plan changes more than the build or settings "
                    "(the requirements, domain or DavDeploy's permissions changed since the last deploy).")
        change = image_or_settings_only(artifact.change_actions)
        if change is not None:
            return f"Waiting for approval: {change}, which the standing approval does not cover."
        return None

    def _finish(self, push: PushDeployment, record: ProjectPushDeploy, principal: Principal) -> None:
        run = self.db.get(GeneratedPlanApplyRun, push.apply_run_id)
        if run is None:
            raise PushDeployError("the deploy is missing")
        if run.state == "APPLIED_HEALTHY":
            push.state, push.detail = "APPLIED", "Deployed and healthy."
        elif run.state == "APPLIED_UNHEALTHY":
            push.state, push.detail = "FAILED", "Deployed, but the health check failed; see the plan page."
        elif run.state in _FAILED_APPLY_STATES:
            push.state, push.detail = "FAILED", run.error_summary or "The deploy failed; see the plan page."


def _aware(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    return value if value.tzinfo else value.replace(tzinfo=UTC)
