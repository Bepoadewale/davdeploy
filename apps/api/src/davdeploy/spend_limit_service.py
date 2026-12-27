"""Product logic for per-project spend limits (see :mod:`davdeploy.spend_limits`).

A limit is stored as soon as a customer sets it. Its AWS Budget is created in
the customer's account once the project has a deployment there, kept in step
when the limit changes, and deleted after a verified teardown. AWS sends every
alert email. A budget problem is recorded on the limit; it never blocks a deploy.
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import select

from davdeploy.models import (
    CloudConnection,
    GeneratedPlanApplyRun,
    GeneratedPlanArtifact,
    ProjectSpendLimit,
)
from davdeploy.spend_limits import (
    ACTUAL_THRESHOLDS,
    FORECAST_THRESHOLD,
    SPEND_SESSION_PREFIX,
    budget_name,
    delete_budget,
    read_spend,
    spend_role_arn,
    sync_budget,
    validate_limit,
)

_LOG = logging.getLogger("davdeploy.spend_limits")
_DEPLOYED = frozenset({"APPLIED_HEALTHY", "APPLIED_UNHEALTHY"})
_FINISHED = _DEPLOYED | {"DESTROYED_VERIFIED"}
# A budget that could not be kept in step is tried again when its page is next read.
_RETRY_AFTER = timedelta(minutes=10)
_ROLE_MISSING_CODES = frozenset({"AccessDenied", "AccessDeniedException"})


class SpendLimitMixin:
    """Mixed into ProductService, which supplies db, audit, secrets and project lookups."""

    db: Any
    connection_secrets: Any

    # --- reading and setting a limit -------------------------------------------------

    def spend_limit_detail(self, principal: Any, project_id: str) -> dict[str, Any]:
        project = self._project(principal, project_id)  # type: ignore[attr-defined]
        limit = self.db.get(ProjectSpendLimit, project.id)
        if limit is None:
            return {"project_id": project.id, "configured": False, **self._spend_constants()}
        now = datetime.now(UTC)
        synced = _aware(limit.synced_at)
        # Any budget not synced in the last ten minutes is brought in step: a missing
        # role now installed, a teardown, or a cost tag AWS has now seen.
        if synced is None or now - synced >= _RETRY_AFTER:
            self._sync_spend_limit(limit)
        spend = None
        if limit.budget_state == "ACTIVE":
            spend = self._live_spend(limit)
        return self._spend_payload(limit, spend)

    def set_spend_limit(
        self, principal: Any, project_id: str, monthly_limit_usd: object, alert_emails: object
    ) -> dict[str, Any]:
        self._require_workspace_admin(principal)  # type: ignore[attr-defined]
        project = self._project(principal, project_id)  # type: ignore[attr-defined]
        amount, emails = validate_limit(monthly_limit_usd, alert_emails)
        limit = self.db.get(ProjectSpendLimit, project.id)
        if limit is None:
            limit = ProjectSpendLimit(
                project_id=project.id,
                organization_id=project.organization_id,
                budget_name=budget_name(project.id),
                budget_state="WAITING_FOR_DEPLOYMENT",
                cost_tag_state="UNKNOWN",
                monthly_limit_usd=amount,
                alert_emails=emails,
                updated_by_subject=principal.subject,
            )
            self.db.add(limit)
        else:
            limit.monthly_limit_usd = amount
            limit.alert_emails = emails
            limit.updated_by_subject = principal.subject
        self.audit(  # type: ignore[attr-defined]
            principal,
            "project.spend_limit_set",
            "project",
            project.id,
            {"monthly_limit_usd": amount, "alert_email_count": len(emails)},
        )
        self.db.commit()
        self._sync_spend_limit(limit)
        return self._spend_payload(limit, self._live_spend(limit) if limit.budget_state == "ACTIVE" else None)

    # --- keeping the AWS Budget in step ----------------------------------------------

    def sync_spend_limit_after_apply(self, apply_run_id: str, state: str) -> None:
        """Called with the final state an apply run was just given: never raises.

        ``state`` is passed in because the reconcile writes it with a bulk
        update, which leaves this session's copy of the run unchanged.
        """
        try:
            run = self.db.get(GeneratedPlanApplyRun, apply_run_id)
            limit = self.db.get(ProjectSpendLimit, run.project_id) if run is not None else None
            if limit is not None and state in _FINISHED:
                self._sync_spend_limit(limit)
        except Exception:  # noqa: BLE001 - a budget must never fail the apply it follows
            self.db.rollback()
            _LOG.warning("spend limit sync after apply failed: run=%s", apply_run_id, exc_info=True)

    def _spend_target(self, limit: ProjectSpendLimit) -> tuple[str, CloudConnection | None, str | None]:
        """Whether the project is deployed now, and through which connection and account."""
        # Plain columns, never the ORM row: the reconcile writes the final state with a
        # bulk update, and this session (expire_on_commit=False) may still hold the run
        # with its earlier state.
        run = self.db.execute(
            select(GeneratedPlanApplyRun.state, GeneratedPlanApplyRun.artifact_id)
            .where(
                GeneratedPlanApplyRun.project_id == limit.project_id,
                GeneratedPlanApplyRun.organization_id == limit.organization_id,
                GeneratedPlanApplyRun.state.in_(_FINISHED),
            )
            .order_by(GeneratedPlanApplyRun.finished_at.desc(), GeneratedPlanApplyRun.created_at.desc())
            .limit(1)
        ).first()
        if run is None:
            return "NOT_DEPLOYED", None, None
        artifact = self.db.get(GeneratedPlanArtifact, run.artifact_id)
        source = self._artifact_source_run(artifact) if artifact is not None else None  # type: ignore[attr-defined]
        document = source.request_document if source is not None and isinstance(source.request_document, dict) else {}
        connection = self.db.get(CloudConnection, document.get("connection_id")) if document.get("connection_id") else None
        if connection is not None and connection.organization_id != limit.organization_id:
            connection = None
        account_id = artifact.target_account_id if artifact is not None else None
        return ("TORN_DOWN" if run.state == "DESTROYED_VERIFIED" else "DEPLOYED"), connection, account_id

    def _sync_spend_limit(self, limit: ProjectSpendLimit) -> None:
        status, connection, account_id = self._spend_target(limit)
        limit.synced_at = datetime.now(UTC)
        if status == "NOT_DEPLOYED":
            limit.budget_state, limit.last_error = "WAITING_FOR_DEPLOYMENT", None
            self.db.commit()
            return
        if connection is None or not account_id or not connection.external_id_secret_ref:
            limit.budget_state, limit.last_error = "FAILED", "the deployment's AWS connection is unavailable"
            self.db.commit()
            return
        limit.cloud_connection_id, limit.account_id = connection.id, account_id
        try:
            budgets, ce = self._spend_clients(connection, account_id)
            if status == "TORN_DOWN":
                delete_budget(budgets, account_id=account_id, project_id=limit.project_id)
                limit.budget_state, limit.last_error = "REMOVED", None
            else:
                result = sync_budget(
                    budgets, ce, account_id=account_id, project_id=limit.project_id,
                    monthly_limit_usd=limit.monthly_limit_usd, alert_emails=list(limit.alert_emails or ()),
                )
                limit.budget_state, limit.cost_tag_state, limit.last_error = (
                    result.budget_state, result.cost_tag_state, None)
        except ClientError as error:
            code = str(error.response.get("Error", {}).get("Code", ""))
            if code in _ROLE_MISSING_CODES:
                limit.budget_state = "ROLE_MISSING"
                limit.last_error = "the connection's spend alerts role is not installed or not trusted"
            else:
                limit.budget_state = "FAILED"
                limit.last_error = f"AWS refused the budget change ({code or 'error'})"[:200]
        except (BotoCoreError, ValueError, KeyError, TypeError) as error:
            limit.budget_state, limit.last_error = "FAILED", f"the budget could not be updated ({type(error).__name__})"
        self.db.commit()

    def _spend_clients(self, connection: CloudConnection, account_id: str) -> tuple[Any, Any]:
        """Budgets and Cost Explorer clients for the connection's spend alerts role."""
        factory = getattr(self, "spend_client_factory", None)
        if factory is not None:
            return factory(connection, account_id)
        external_id = self.connection_secrets.get_external_id(connection.external_id_secret_ref)
        assumed = boto3.client("sts").assume_role(
            RoleArn=spend_role_arn(account_id, connection.id),
            RoleSessionName=f"{SPEND_SESSION_PREFIX}{connection.id[:8]}",
            ExternalId=external_id,
            DurationSeconds=900,
        )["Credentials"]
        session = boto3.Session(
            aws_access_key_id=assumed["AccessKeyId"],
            aws_secret_access_key=assumed["SecretAccessKey"],
            aws_session_token=assumed["SessionToken"],
        )
        return session.client("budgets", region_name="us-east-1"), session.client("ce", region_name="us-east-1")

    def _live_spend(self, limit: ProjectSpendLimit) -> dict[str, Any] | None:
        connection = self.db.get(CloudConnection, limit.cloud_connection_id) if limit.cloud_connection_id else None
        if connection is None or not limit.account_id:
            return None
        try:
            budgets, _ = self._spend_clients(connection, limit.account_id)
            return read_spend(budgets, account_id=limit.account_id, project_id=limit.project_id)
        except (BotoCoreError, ClientError, ValueError, KeyError, TypeError):
            return None

    # --- the role and its setup link -------------------------------------------------

    def _spend_role_quick_create_setup(
        self, principal: Any, connection: CloudConnection, account_id: str
    ) -> dict[str, object]:
        """Add the spend alerts role to a connection made before it was part of the connect stack."""
        self._require_workspace_admin(principal)  # type: ignore[attr-defined]
        template_url = os.getenv("DAVDEPLOY_AWS_SPEND_TEMPLATE_URL", "").strip()
        broker = (os.getenv("DAVDEPLOY_DISCOVERY_BROKER_ROLE_ARN") or os.getenv(
            "DAVDEPLOY_CONTROL_PLANE_ROLE_ARN") or "").strip()
        if not template_url or not broker:
            raise RuntimeError("spend alerts setup is not configured")
        if (
            connection.provider != "aws"
            or connection.setup_state != "VERIFIED"
            or not connection.external_id_secret_ref
            or connection.account_id != account_id
        ):
            raise ValueError("verify this AWS connection before adding spend alerts")
        external_id = self.connection_secrets.get_external_id(connection.external_id_secret_ref)
        stack_name = f"davdeploy-Spend-{connection.id}"
        parameters = {
            "davdeployDiscoveryBrokerRoleArn": broker,
            "ExternalId": external_id,
            "ConnectionId": connection.id,
        }
        quick_create_url = (
            "https://console.aws.amazon.com/cloudformation/home#/stacks/create/review?"
            + urlencode({"templateURL": template_url, "stackName": stack_name})
            + "&"
            + urlencode({f"param_{key}": value for key, value in parameters.items()})
        )
        self.audit(  # type: ignore[attr-defined]
            principal,
            "cloud_connection.spend_role_setup_generated",
            "cloud_connection",
            connection.id,
            {"account_id": account_id, "stack_name": stack_name},
        )
        self.db.commit()
        return {
            "connection_id": connection.id,
            "account_id": account_id,
            "stack_name": stack_name,
            "template_path": "infrastructure/cloudformation/customer-spend-role.yaml",
            "quick_create_url": quick_create_url,
            "customer_steps": [
                "Open the AWS Quick Create link in the connected AWS account.",
                (
                    "Create the stack. Its one role can manage only DavDeploy project budgets "
                    "(named davdeploy-*) and turn on the DavDeployProject cost allocation tag."
                ),
                "Return to DavDeploy: spend alerts start on the next page load.",
            ],
        }

    # --- payloads --------------------------------------------------------------------

    @staticmethod
    def _spend_constants() -> dict[str, Any]:
        return {
            "alert_thresholds_percent": list(ACTUAL_THRESHOLDS),
            "forecast_alert_percent": FORECAST_THRESHOLD,
            "alerts_sent_by": "AWS Budgets",
        }

    @staticmethod
    def _spend_payload(limit: ProjectSpendLimit, spend: dict[str, Any] | None) -> dict[str, Any]:
        return {
            "project_id": limit.project_id,
            "configured": True,
            "monthly_limit_usd": limit.monthly_limit_usd,
            "alert_emails": list(limit.alert_emails or ()),
            **SpendLimitMixin._spend_constants(),
            "budget": {
                "name": limit.budget_name,
                "state": limit.budget_state,
                "account_id": limit.account_id,
                "connection_id": limit.cloud_connection_id,
                "cost_tag_state": limit.cost_tag_state,
                "last_error": limit.last_error,
                "synced_at": _aware(limit.synced_at).isoformat() if limit.synced_at else None,
            },
            "spend": spend,
            "updated_at": _aware(limit.updated_at).isoformat() if limit.updated_at else None,
        }


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)

