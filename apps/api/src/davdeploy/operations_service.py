"""Product logic for operating a live service (see :mod:`davdeploy.operations`).

The page shows the deployment's health history, its newest log lines and its hourly
requests, errors and latency. Reads happen only when the page asks, in a session of the
customer's deploy role narrowed to reads, and only of the resources the deployment's
own Terraform state names.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import select

from davdeploy.models import CloudConnection, GeneratedPlanApplyRun, InfrastructurePlanRevision
from davdeploy.operations import (
    OPS_SESSION_PREFIX,
    Workload,
    health_history,
    ops_session_policy,
    read_logs,
    read_metrics,
    workload_from_state,
)
from davdeploy.spend_limits import deploy_role_arn

_LOG = logging.getLogger("davdeploy.operations")
_ROLE_UPDATE_CODES = frozenset({"AccessDenied", "AccessDeniedException"})
MAX_HOURS = 168


class OperationsMixin:
    """Mixed into ProductService, which supplies db, the project lookup and the stored state."""

    db: Any
    connection_secrets: Any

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
                                   "deployed": False, "workload": None, "logs": None, "metrics": None,
                                   "role_update": None, "unavailable": None}
        latest = runs[0] if runs else None
        revision = self.db.get(InfrastructurePlanRevision, latest.revision_id) if latest is not None else None
        target = ((revision.content or {}).get("target") or {}) if revision is not None else {}
        if latest is None or latest.state == "DESTROYED_VERIFIED" or not target:
            return payload
        workload = workload_from_state(
            self._environment_state(principal.organization_id, project.id, target))  # type: ignore[attr-defined]
        if workload is None:
            return payload
        payload.update(deployed=True, workload=_workload_payload(workload))
        connection = self.db.get(CloudConnection, target.get("connection_id")) if target.get("connection_id") else None
        if connection is None:
            payload["unavailable"] = "the deployment's AWS connection is gone"
            return payload
        self._read_operations(payload, connection, target, workload, int(hours))
        return payload

    def _read_operations(self, payload: dict[str, Any], connection: CloudConnection, target: dict[str, Any],
                         workload: Workload, hours: int) -> None:
        now = datetime.now(UTC)
        try:
            logs, cloudwatch, elb = self._ops_clients(connection, str(target["account_id"]), str(target["region"]))
            payload["logs"] = {"log_groups": list(workload.log_groups),
                               "events": read_logs(logs, workload.log_groups, since=now - timedelta(hours=hours))}
            payload["metrics"] = read_metrics(cloudwatch, elb, workload, now=now, hours=hours)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") in _ROLE_UPDATE_CODES:
                payload["role_update"] = self._deploy_role_update(connection)  # type: ignore[attr-defined]
                payload["unavailable"] = "role_update_required: the DavDeploy stack in AWS needs its latest update"
            else:
                payload["unavailable"] = "AWS did not return the logs and metrics; try again"
            _LOG.warning("operations read failed: %s", error.response.get("Error", {}).get("Code"))
        except (BotoCoreError, ValueError, KeyError, TypeError):
            payload["unavailable"] = "AWS did not return the logs and metrics; try again"

    def _ops_clients(self, connection: CloudConnection, account_id: str, region: str) -> tuple[Any, Any, Any]:
        """Logs, CloudWatch and load balancing clients in a read-only session of the deploy role."""
        factory = getattr(self, "ops_client_factory", None)
        if factory is not None:
            return factory(connection, account_id, region)
        external_id = self.connection_secrets.get_external_id(connection.external_id_secret_ref)
        assumed = boto3.client("sts").assume_role(
            RoleArn=deploy_role_arn(account_id, connection.id),
            RoleSessionName=f"{OPS_SESSION_PREFIX}{connection.id[:8]}",
            ExternalId=external_id,
            DurationSeconds=900,
            Policy=json.dumps(ops_session_policy(account_id, region), separators=(",", ":")),
        )["Credentials"]
        session = boto3.Session(
            aws_access_key_id=assumed["AccessKeyId"],
            aws_secret_access_key=assumed["SecretAccessKey"],
            aws_session_token=assumed["SessionToken"],
            region_name=region,
        )
        return session.client("logs"), session.client("cloudwatch"), session.client("elbv2")


def _workload_payload(workload: Workload) -> dict[str, Any]:
    return {"kind": workload.kind, "name": workload.name, "endpoint": workload.endpoint,
            "log_groups": list(workload.log_groups), "functions": list(workload.functions)}
