"""Tenant-scoped export construction and private S3 delivery."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from davdeploy.models import Base

EXPORT_FORMAT_VERSION = 1
EXPORT_RETENTION_DAYS = 7
DOWNLOAD_URL_SECONDS = 900
MAX_EXPORT_BYTES = 25 * 1024 * 1024
MAX_EXPORT_ROWS = 50_000
MAX_EXPORT_ATTEMPTS = 3
EXPORT_CLAIM_MINUTES = 5

# Keep this explicit customer-data allowlist in sync with docs/customer-data-inventory.md.
DIRECT_TENANT_TABLES = frozenset(
    {
        "users",
        "workspace_invitations",
        "api_credentials",
        "agent_grants",
        "agent_tokens",
        "workspace_subscriptions",
        "organization_plan_rate_limits",
        "subscription_operation_admissions",
        "usage_records",
        "support_tickets",
        "data_lifecycle_requests",
        "audit_events",
        "projects",
        "repository_connections",
        "repository_analyses",
        "github_app_installations",
        "github_webhook_deliveries",
        "cloud_connections",
        "project_spend_limits",
        "project_app_settings",
        "project_push_deploys",
        "push_deployments",
        "environments",
        "environment_outputs",
        "observed_resources",
        "incidents",
        "recommendations",
        "cloud_inventory_snapshots",
        "cloud_discovery_jobs",
        "platform_jobs",
        "workload_intents",
        "architecture_plans",
        "infrastructure_plans",
        "infrastructure_plan_revisions",
        "infrastructure_plan_decisions",
        "desired_state_publications",
        "terraform_plan_renders",
        "cloud_readiness_preflights",
        "terraform_plan_reviews",
        "generated_plan_runs",
        "generated_plan_run_idempotency_keys",
        "terraform_remote_states",
        "generated_plan_artifacts",
        "generated_plan_permission_preflights",
        "generated_plan_approvals",
        "cloud_execution_runs",
        "cloud_execution_module_instances",
        "deployment_plans",
        "generated_plan_apply_runs",
        "plan_comments",
    }
)

_SENSITIVE_FIELD_PARTS = (
    "secret",
    "token",
    "password",
    "credential",
    "private_key",
    "access_key",
    "external_id",
    "idempotency",
)
_SENSITIVE_VALUE = re.compile(
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|"
    r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|"
    r"\bgh[pousr]_[A-Za-z0-9_]{30,}\b|"
    r"\beyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b|"
    r"(?i:\b(?:api[_ -]?key|client[_ -]?secret|password|token|secret[_ -]?key)\b"
    r"\s*[:=]\s*\S+)"
)


class ExportLimitExceeded(ValueError):
    """The workspace export exceeds a configured safety bound."""


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): ("[REDACTED]" if _is_sensitive_name(str(key)) else _redact(item))
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_redact(item) for item in value]
    if isinstance(value, (datetime,)):
        return value.isoformat()
    if isinstance(value, bytes):
        return "[OMITTED_BINARY_DATA]"
    if isinstance(value, str) and _SENSITIVE_VALUE.search(value):
        return "[REDACTED]"
    return value


def _is_sensitive_name(name: str) -> bool:
    lowered = name.lower()
    return any(part in lowered for part in _SENSITIVE_FIELD_PARTS)


def _row_dict(table, row: dict[str, Any]) -> dict[str, Any]:
    result = {
        column.name: ("[REDACTED]" if _is_sensitive_name(column.name) else _redact(row[column.name]))
        for column in table.columns
        if column.name in row
    }
    if table.name == "environment_outputs" and str(row.get("sensitive", "")).lower() in {
        "true",
        "1",
        "yes",
    }:
        result["value"] = "[REDACTED]"
    return result


class _ExportCollector:
    def __init__(self, tables: tuple[Any, ...]) -> None:
        self.rows_by_table: dict[str, dict[tuple[Any, ...], dict[str, Any]]] = {
            table.name: {} for table in tables
        }
        self.primary_keys = {
            table.name: tuple(column.name for column in table.primary_key.columns)
            for table in tables
        }
        self.row_count = 0
        self.encoded_row_bytes = 0

    def add(self, table, mapping: Any) -> bool:
        row = dict(mapping)
        key = tuple(row.get(name) for name in self.primary_keys[table.name])
        if key in self.rows_by_table[table.name]:
            return False
        sanitized = _row_dict(table, row)
        self.row_count += 1
        self.encoded_row_bytes += len(json.dumps(sanitized, default=str).encode("utf-8"))
        if self.row_count > MAX_EXPORT_ROWS or self.encoded_row_bytes > MAX_EXPORT_BYTES:
            raise ExportLimitExceeded("workspace export exceeds the configured size limit")
        self.rows_by_table[table.name][key] = row
        return True


def _references_by_parent(tables: tuple[Any, ...]) -> dict[str, list[tuple[Any, Any]]]:
    references: dict[str, list[tuple[Any, Any]]] = {}
    for child in tables:
        for constraint in child.foreign_key_constraints:
            try:
                parent_name = constraint.elements[0].column.table.name
            except (AttributeError, IndexError):
                continue
            references.setdefault(parent_name, []).append((child, constraint))
    return references


def _collect_direct_tenant_rows(
    db: Session, tables: tuple[Any, ...], organization_id: str, collector: _ExportCollector
) -> None:
    for table in tables:
        if table.name in DIRECT_TENANT_TABLES:
            statement = select(table).where(table.c.organization_id == organization_id)
        elif table.name == "organizations" and "id" in table.c:
            statement = select(table).where(table.c.id == organization_id)
        else:
            continue
        for mapping in db.execute(statement).mappings().yield_per(250):
            collector.add(table, mapping)


def _collect_child_rows_for_constraint(
    db: Session,
    parent_name: str,
    parent_rows: tuple[dict[str, Any], ...],
    child_table,
    constraint,
    collector: _ExportCollector,
) -> bool:
    if "organization_id" in child_table.c or child_table.name == "organizations":
        return False
    elements = tuple(constraint.elements)
    if not elements or any(element.column.table.name != parent_name for element in elements):
        return False
    child_columns = tuple(child_table.c[element.parent.name] for element in elements)
    target_columns = tuple(element.column for element in elements)
    values = {
        tuple(row.get(column.name) for column in target_columns)
        for row in parent_rows
        if all(row.get(column.name) is not None for column in target_columns)
    }
    if not values:
        return False
    predicate = (
        child_columns[0].in_({value[0] for value in values})
        if len(child_columns) == 1
        else tuple_(*child_columns).in_(values)
    )
    found_any = False
    for mapping in db.execute(select(child_table).where(predicate)).mappings().yield_per(250):
        found_any = collector.add(child_table, mapping) or found_any
    return found_any


def _collect_foreign_key_children(
    db: Session,
    references: dict[str, list[tuple[Any, Any]]],
    collector: _ExportCollector,
) -> None:
    changed = True
    while changed:
        changed = False
        for parent_name, children in references.items():
            parent_rows = tuple(collector.rows_by_table[parent_name].values())
            for child_table, constraint in children:
                changed = _collect_child_rows_for_constraint(
                    db, parent_name, parent_rows, child_table, constraint, collector
                ) or changed


def _export_records(tables: tuple[Any, ...], collector: _ExportCollector) -> dict[str, list[dict]]:
    return {
        table.name: [
            _row_dict(table, row)
            for _, row in sorted(
                collector.rows_by_table[table.name].items(), key=lambda item: repr(item[0])
            )
        ]
        for table in tables
        if collector.rows_by_table[table.name]
    }


def build_organization_export(
    db: Session,
    *,
    organization_id: str,
    request_id: str,
    created_at: datetime | None = None,
) -> bytes:
    """Serialize directly scoped rows and their FK-owned children for one organization."""
    tables = tuple(Base.metadata.sorted_tables)
    collector = _ExportCollector(tables)
    _collect_direct_tenant_rows(db, tables, organization_id, collector)
    _collect_foreign_key_children(db, _references_by_parent(tables), collector)
    records = _export_records(tables, collector)
    document = {
        "format": "davdeploy-workspace-export",
        "format_version": EXPORT_FORMAT_VERSION,
        "request_id": request_id,
        "organization_id": organization_id,
        "created_at": (created_at or datetime.now(UTC)).isoformat(),
        "records": records,
        "excluded_data": [
            "credential and secret values, token digests, and sensitive environment outputs",
            "S3 object contents; object references stored in the control plane may be included",
            "customer-owned AWS resources and GitHub App installation state",
        ],
    }
    encoded = json.dumps(document, sort_keys=True, separators=(",", ":"), default=str).encode()
    if len(encoded) > MAX_EXPORT_BYTES:
        raise ExportLimitExceeded("workspace export exceeds the configured size limit")
    return encoded


def export_object_key(organization_id: str, request_id: str) -> str:
    try:
        parsed_request_id = uuid.UUID(request_id)
    except (AttributeError, ValueError):
        parsed_request_id = None
    if parsed_request_id is None or str(parsed_request_id) != request_id.lower():
        raise ValueError("workspace export request identifier is invalid")
    return f"{export_tenant_prefix(organization_id)}{request_id}/workspace-export-v{EXPORT_FORMAT_VERSION}.json"


def export_tenant_prefix(organization_id: str) -> str:
    """Every export object of one workspace, including any whose request failed, is under this prefix."""
    return f"workspace-exports/{hashlib.sha256(organization_id.encode('utf-8')).hexdigest()}/"


def upload_organization_export(
    db: Session,
    *,
    organization_id: str,
    request_id: str,
    s3_client=None,
    now: datetime | None = None,
) -> dict[str, Any]:
    bucket = os.getenv("DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET", "").strip()
    expected_bucket_owner = os.getenv("DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET_OWNER", "").strip()
    if not bucket or not re.fullmatch(r"\d{12}", expected_bucket_owner):
        raise RuntimeError("customer data export storage is not configured")
    created_at = now or datetime.now(UTC)
    body = build_organization_export(
        db,
        organization_id=organization_id,
        request_id=request_id,
        created_at=created_at,
    )
    digest = hashlib.sha256(body).hexdigest()
    checksum = base64.b64encode(bytes.fromhex(digest)).decode("ascii")
    key = export_object_key(organization_id, request_id)
    client = s3_client or boto3.client("s3")
    put_result = client.put_object(
        Bucket=bucket,
        ExpectedBucketOwner=expected_bucket_owner,
        Key=key,
        Body=body,
        ContentType="application/json",
        ServerSideEncryption="AES256",
        ChecksumSHA256=checksum,
        Metadata={"sha256": digest, "request-id": request_id},
    )
    version_id = put_result.get("VersionId")
    if not isinstance(version_id, str) or not version_id or version_id == "null":
        raise RuntimeError("workspace export bucket versioning is not enabled")
    head_params = {
        "Bucket": bucket,
        "ExpectedBucketOwner": expected_bucket_owner,
        "Key": key,
        "ChecksumMode": "ENABLED",
    }
    if version_id:
        head_params["VersionId"] = version_id
    head = client.head_object(**head_params)
    if (
        head.get("ServerSideEncryption") != "AES256"
        or head.get("Metadata", {}).get("sha256") != digest
        or head.get("ContentLength") != len(body)
        or head.get("ChecksumSHA256") != checksum
    ):
        raise RuntimeError("workspace export object verification failed")
    expires_at = created_at + timedelta(days=EXPORT_RETENTION_DAYS)
    return {
        "bucket": bucket,
        "key": key,
        "sha256": digest,
        "byte_count": len(body),
        "version_id": version_id,
        "expires_at": expires_at.isoformat(),
        "format_version": EXPORT_FORMAT_VERSION,
    }


def create_download_url(
    *,
    bucket: str,
    key: str,
    sha256: str,
    byte_count: int,
    version_id: str,
    expected_bucket_owner: str,
    s3_client=None,
    now: datetime | None = None,
) -> dict[str, Any]:
    client = s3_client or boto3.client("s3")
    expires_in = DOWNLOAD_URL_SECONDS
    if not re.fullmatch(r"\d{12}", expected_bucket_owner):
        raise RuntimeError("customer data export storage is not configured")
    params = {
        "Bucket": bucket,
        "ExpectedBucketOwner": expected_bucket_owner,
        "Key": key,
        "VersionId": version_id,
        "ChecksumMode": "ENABLED",
    }
    head = client.head_object(**params)
    if (
        head.get("ServerSideEncryption") != "AES256"
        or head.get("Metadata", {}).get("sha256") != sha256
        or head.get("ContentLength") != byte_count
        or head.get("ChecksumSHA256") != base64.b64encode(bytes.fromhex(sha256)).decode("ascii")
    ):
        raise RuntimeError("workspace export object verification failed")
    url = client.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": bucket,
            "ExpectedBucketOwner": expected_bucket_owner,
            "Key": key,
            "VersionId": version_id,
            "ResponseContentType": "application/json",
            "ResponseContentDisposition": 'attachment; filename="davdeploy-workspace-export.json"',
        },
        ExpiresIn=expires_in,
    )
    return {
        "url": url,
        "expires_at": ((now or datetime.now(UTC)) + timedelta(seconds=expires_in)).isoformat(),
    }
