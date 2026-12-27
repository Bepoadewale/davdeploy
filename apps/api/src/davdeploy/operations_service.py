"""Product logic for operating a live service (see :mod:`davdeploy.operations`).

The page shows the deployment's health history, its newest log lines, its hourly
requests, errors and latency, and its alarms. Reads happen only when the page asks, in a
session of the customer's deploy role narrowed to reads, and only of the resources the
deployment's own Terraform state names. After each finished deploy, and whenever the
spend-alert recipients change, the alarms are brought in step in a session narrowed to
DavDeploy's own alarms and alert topic.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import select

from davdeploy.models import (
    CloudConnection,
    GeneratedPlanApplyRun,
    InfrastructurePlanRevision,
    ProjectSpendLimit,
)
from davdeploy.operations import (
    OPS_SESSION_PREFIX,
    Workload,
    health_history,
    ops_session_policy,
    read_alarms,
    read_logs,
    read_metrics,
    remove_alarms,
    sync_alarms,
    workload_from_state,
)
from davdeploy.spend_limits import deploy_role_arn

_LOG = logging.getLogger("davdeploy.operations")
_ROLE_UPDATE_CODES = frozenset({"AccessDenied", "AccessDeniedException", "AuthorizationError"})
_FINISHED = ("APPLIED_HEALTHY", "DESTROYED_VERIFIED")
MAX_HOURS = 168


class OperationsMixin:
    """Mixed into ProductService, which supplies db, the project lookup and the stored state."""

    db: Any
    connection_secrets: Any

    # --- the page ------------------------------------------------------------------

    def operations_detail(self, principal: Any, project_id: str, hours: int = 24) -> dict[str, Any]:
        project = self._project(principal, project_id)  # type: ignore[attr-defined]
        if not 1 <= int(hours) <= MAX_HOURS:
            raise ValueError(f"hours must be between 1 and {MAX_HOURS}")
        runs = self.db.scalars(
            select(GeneratedPlanApplyRun)
            .where(GeneratedPlanApplyRun.project_id == project.id,
                   GeneratedPlanApplyRun.organization_id == principal.organization_id)
            .order_by(GeneratedPlanApplyRun.created_at.desc()).limit(50)
        ).all()
        payload: dict[str, Any] = {"project_id": project.id, "hours": int(hours), "health_history": health_history(runs),
                                   "deployed": False, "workload": None, "logs": None, "metrics": None, "alarms": None,
                                   "alarm_recipients": self._alarm_recipients(project.id),
                                   "role_update": None, "unavailable": None}
        live = self._live_workload(principal.organization_id, project.id, runs[0] if runs else None)
        if live is None:
            return payload
        workload, connection, target = live
        payload.update(deployed=True, workload=_workload_payload(workload))
        if connection is None:
            payload["unavailable"] = "the deployment's AWS connection is gone"
            return payload
        self._read_operations(payload, connection, target, workload, project.id, int(hours))
        return payload

    def _alarm_recipients(self, project_id: str) -> list[str]:
        limit = self.db.get(ProjectSpendLimit, project_id)
        return list(limit.alert_emails or ()) if limit is not None else []

    def _live_workload(
        self, organization_id: str, project_id: str, latest: GeneratedPlanApplyRun | None, state: str | None = None
    ) -> tuple[Workload, CloudConnection | None, dict[str, Any]] | None:
        """The deployed workload, its connection and target, or None when nothing is deployed."""
        revision = self.db.get(InfrastructurePlanRevision, latest.revision_id) if latest is not None else None
        target = ((revision.content or {}).get("target") or {}) if revision is not None else {}
        if latest is None or (state or latest.state) == "DESTROYED_VERIFIED" or not target:
            return None
        workload = workload_from_state(
            self._environment_state(organization_id, project_id, target))  # type: ignore[attr-defined]
        if workload is None:
            return None
        connection = self.db.get(CloudConnection, target.get("connection_id")) if target.get("connection_id") else None
        if connection is not None and connection.organization_id != organization_id:
            connection = None
        return workload, connection, target

    def _read_operations(self, payload: dict[str, Any], connection: CloudConnection, target: dict[str, Any],
                         workload: Workload, project_id: str, hours: int) -> None:
        now = datetime.now(UTC)
        try:
            clients = self._ops_clients(connection, str(target["account_id"]), str(target["region"]), alarms=False)
            payload["logs"] = {"log_groups": list(workload.log_groups),
                               "events": read_logs(clients["logs"], workload.log_groups,
                                                   since=now - timedelta(hours=hours))}
            payload["metrics"] = read_metrics(clients["cloudwatch"], clients["elb"], workload, now=now, hours=hours)
            payload["alarms"] = read_alarms(clients["cloudwatch"], project_id)
        except ClientError as error:
            self._note_ops_error(payload, connection, error)
        except (BotoCoreError, ValueError, KeyError, TypeError):
            payload["unavailable"] = "AWS did not return the logs and metrics; try again"

    def _note_ops_error(self, payload: dict[str, Any], connection: CloudConnection, error: ClientError) -> None:
        code = error.response.get("Error", {}).get("Code")
        if code in _ROLE_UPDATE_CODES:
            payload["role_update"] = self._deploy_role_update(connection)  # type: ignore[attr-defined]
            payload["unavailable"] = "role_update_required: the DavDeploy stack in AWS needs its latest update"
        else:
            payload["unavailable"] = "AWS did not return the logs and metrics; try again"
        _LOG.warning("operations read failed: %s", code)

    # --- alarms --------------------------------------------------------------------

    def sync_alarms_after_apply(self, apply_run_id: str, state: str) -> None:
        """Called with the final state an apply run was just given: never raises."""
        try:
            run = self.db.get(GeneratedPlanApplyRun, apply_run_id)
            if run is not None and state in _FINISHED:
                self._sync_project_alarms(run.organization_id, run.project_id, run, state)
        except Exception:  # noqa: BLE001 - alarms must never fail the apply they follow
            self.db.rollback()
            _LOG.warning("alarm sync after apply failed: run=%s", apply_run_id, exc_info=True)

    def sync_alarms_for_project(self, organization_id: str, project_id: str) -> None:
        """After the recipients change: bring the live deployment's alarms in step. Never raises."""
        try:
            latest = self.db.scalars(
                select(GeneratedPlanApplyRun)
                .where(GeneratedPlanApplyRun.project_id == project_id,
                       GeneratedPlanApplyRun.organization_id == organization_id,
                       GeneratedPlanApplyRun.state.in_(_FINISHED))
                .order_by(GeneratedPlanApplyRun.created_at.desc()).limit(1)
            ).first()
            if latest is not None:
                self._sync_project_alarms(organization_id, project_id, latest, latest.state)
        except Exception:  # noqa: BLE001 - a spend limit save never fails on its alarms
            self.db.rollback()
            _LOG.warning("alarm sync failed: project=%s", project_id, exc_info=True)

    def _sync_project_alarms(self, organization_id: str, project_id: str, run: GeneratedPlanApplyRun,
                             state: str) -> None:
        revision = self.db.get(InfrastructurePlanRevision, run.revision_id)
        target = ((revision.content or {}).get("target") or {}) if revision is not None else {}
        connection = self.db.get(CloudConnection, target.get("connection_id")) if target.get("connection_id") else None
        if connection is None or connection.organization_id != organization_id or not target.get("account_id"):
            return
        account_id, region = str(target["account_id"]), str(target["region"])
        clients = self._ops_clients(connection, account_id, region, alarms=True)
        live = self._live_workload(organization_id, project_id, run, state)
        if live is None:
            remove_alarms(clients["cloudwatch"], clients["sns"], project_id=project_id, account_id=account_id,
                          region=region)
            return
        result = sync_alarms(clients["cloudwatch"], clients["sns"], clients["elb"], live[0], project_id=project_id,
                             account_id=account_id, region=region, emails=self._alarm_recipients(project_id))
        _LOG.info("alarms synced: project=%s state=%s count=%d", project_id, result["state"], len(result["alarms"]))

    # --- the session ---------------------------------------------------------------

    def _ops_clients(self, connection: CloudConnection, account_id: str, region: str, *, alarms: bool) -> dict[str, Any]:
        """Logs, CloudWatch, load balancing and SNS clients in a narrowed session of the deploy role."""
        factory = getattr(self, "ops_client_factory", None)
        if factory is not None:
            return factory(connection, account_id, region, alarms)
        external_id = self.connection_secrets.get_external_id(connection.external_id_secret_ref)
        assumed = boto3.client("sts").assume_role(
            RoleArn=deploy_role_arn(account_id, connection.id),
            RoleSessionName=f"{OPS_SESSION_PREFIX}{connection.id[:8]}",
            ExternalId=external_id,
            DurationSeconds=900,
            Policy=json.dumps(ops_session_policy(account_id, region, alarms=alarms), separators=(",", ":")),
        )["Credentials"]
        session = boto3.Session(
            aws_access_key_id=assumed["AccessKeyId"],
            aws_secret_access_key=assumed["SecretAccessKey"],
            aws_session_token=assumed["SessionToken"],
            region_name=region,
        )
        return {name: session.client(service) for name, service in
                (("logs", "logs"), ("cloudwatch", "cloudwatch"), ("elb", "elbv2"), ("sns", "sns"))}


def _workload_payload(workload: Workload) -> dict[str, Any]:
    return {"kind": workload.kind, "name": workload.name, "endpoint": workload.endpoint,
            "log_groups": list(workload.log_groups), "functions": list(workload.functions)}
