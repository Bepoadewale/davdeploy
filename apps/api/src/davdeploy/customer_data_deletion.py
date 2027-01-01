"""Exact, tenant-scoped deletion of control-plane rows and recorded S3 objects."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import boto3
from botocore.exceptions import ClientError
from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from davdeploy.customer_data_exports import (
    DIRECT_TENANT_TABLES,
    _collect_direct_tenant_rows,
    _collect_foreign_key_children,
    _references_by_parent,
    export_object_key,
    export_tenant_prefix,
)
from davdeploy.generated_plan_artifacts import (
    GeneratedPlanArtifactError,
    S3GeneratedPlanArtifactStore,
)
from davdeploy.models import Base
from davdeploy.nova_plan_dispatch import NovaPlanOnlyDispatcher

_STORAGE_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")


class DeletionInventoryIncomplete(RuntimeError):
    """The recorded inventory cannot prove that deletion can be safely completed."""


@dataclass(frozen=True)
class ObjectKeyScope:
    bucket: str
    key: str
    expected_owner: str
    recorded_versions: frozenset[str] = frozenset()
    unique_key: bool = False


@dataclass
class _DeletionCollector:
    rows_by_table: dict[str, dict[tuple[Any, ...], dict[str, Any]]]
    primary_keys: dict[str, tuple[str, ...]]

    @classmethod
    def for_tables(cls, tables: tuple[Any, ...]) -> _DeletionCollector:
        return cls(
            rows_by_table={table.name: {} for table in tables},
            primary_keys={
                table.name: tuple(column.name for column in table.primary_key.columns)
                for table in tables
            },
        )

    def add(self, table, mapping: Any) -> bool:
        row = dict(mapping)
        key = tuple(row.get(name) for name in self.primary_keys[table.name])
        if key in self.rows_by_table[table.name]:
            return False
        self.rows_by_table[table.name][key] = row
        return True


def collect_organization_rows(db: Session, organization_id: str) -> tuple[tuple[Any, ...], _DeletionCollector]:
    tables = tuple(Base.metadata.sorted_tables)
    collector = _DeletionCollector.for_tables(tables)
    _collect_direct_tenant_rows(db, tables, organization_id, collector)
    _collect_foreign_key_children(db, _references_by_parent(tables), collector)
    return tables, collector


def _add_object_scope(
    scopes: dict[tuple[str, str], dict[str, Any]],
    *,
    bucket: str,
    key: str,
    owner: str,
    version_id: str | None,
    unique_key: bool = False,
) -> None:
    if not bucket or not key or not owner or len(owner) != 12 or not owner.isdigit():
        raise DeletionInventoryIncomplete("S3 deletion configuration or object reference is incomplete")
    if "\x00" in key or key.startswith("/") or ".." in key.split("/"):
        raise DeletionInventoryIncomplete("S3 deletion object key is invalid")
    if version_id is not None and (not version_id or version_id == "null"):
        raise DeletionInventoryIncomplete("S3 object version is not recorded")
    identity = (bucket, key)
    entry = scopes.setdefault(
        identity,
        {"owner": owner, "versions": set(), "unique_key": unique_key},
    )
    if entry["owner"] != owner:
        raise DeletionInventoryIncomplete("S3 object owner metadata conflicts")
    if version_id:
        entry["versions"].add(version_id)
    entry["unique_key"] = entry["unique_key"] or unique_key


def _add_plan_artifact_scopes(
    scopes: dict[tuple[str, str], dict[str, Any]],
    collector: _DeletionCollector,
    *,
    organization_id: str,
    bucket: str,
    bucket_owner: str,
) -> None:
    for row in collector.rows_by_table.get("generated_plan_artifacts", {}).values():
        if not bucket:
            raise DeletionInventoryIncomplete("Nova plan artifact storage is not configured")
        if row.get("artifact_bucket") != bucket or (
            row.get("workspace_artifact_bucket")
            and row.get("workspace_artifact_bucket") != bucket
        ):
            raise DeletionInventoryIncomplete("generated plan object uses an unexpected bucket")
        try:
            artifact_build_arn = S3GeneratedPlanArtifactStore._build_arn_from_key(
                row.get("artifact_key", "")
            )
            expected_artifact_key = S3GeneratedPlanArtifactStore._key(
                organization_id,
                row["project_id"],
                row["revision_id"],
                row["run_id"],
                row["saved_plan_sha256"],
                build_arn=artifact_build_arn,
            )
            if row.get("artifact_key") != expected_artifact_key:
                raise DeletionInventoryIncomplete(
                    "generated plan object does not match its recorded tenant identity"
                )
            workspace_key = row.get("workspace_artifact_key")
            if workspace_key:
                workspace_build_arn = S3GeneratedPlanArtifactStore._build_arn_from_key(
                    workspace_key
                )
                expected_workspace_key = S3GeneratedPlanArtifactStore._key(
                    organization_id,
                    row["project_id"],
                    row["revision_id"],
                    row["run_id"],
                    row["workspace_sha256"],
                    build_arn=workspace_build_arn,
                    artifact_kind="workspace",
                )
                if workspace_key != expected_workspace_key:
                    raise DeletionInventoryIncomplete(
                        "workspace object does not match its recorded tenant identity"
                    )
        except DeletionInventoryIncomplete:
            raise
        except (GeneratedPlanArtifactError, KeyError, TypeError, ValueError) as error:
            raise DeletionInventoryIncomplete(
                "generated plan object identity is incomplete"
            ) from error
        _add_object_scope(
            scopes,
            bucket=row.get("artifact_bucket"),
            key=row.get("artifact_key"),
            owner=bucket_owner,
            version_id=row.get("artifact_version_id"),
            unique_key=True,
        )
        if row.get("workspace_artifact_key"):
            _add_object_scope(
                scopes,
                bucket=row.get("workspace_artifact_bucket") or row.get("artifact_bucket"),
                key=row.get("workspace_artifact_key"),
                owner=bucket_owner,
                version_id=row.get("workspace_artifact_version_id"),
                unique_key=True,
            )


def _add_terraform_state_scopes(
    scopes: dict[tuple[str, str], dict[str, Any]],
    collector: _DeletionCollector,
    *,
    bucket: str,
    bucket_owner: str,
) -> None:
    for row in collector.rows_by_table.get("terraform_state_writes", {}).values():
        if not str(row.get("object_key", "")).startswith(
            f"terraform-state/{row.get('state_id')}/"
        ):
            raise DeletionInventoryIncomplete("Terraform state object is outside its state prefix")
        _add_object_scope(
            scopes,
            bucket=bucket,
            key=row.get("object_key"),
            owner=bucket_owner,
            version_id=row.get("object_version_id"),
            unique_key=True,
        )
    for row in collector.rows_by_table.get("terraform_remote_states", {}).values():
        if row.get("latest_object_key"):
            if not str(row["latest_object_key"]).startswith(
                f"terraform-state/{row.get('id')}/"
            ):
                raise DeletionInventoryIncomplete("Terraform state object is outside its state prefix")
            _add_object_scope(
                scopes,
                bucket=bucket,
                key=row["latest_object_key"],
                owner=bucket_owner,
                version_id=row.get("latest_version_id"),
                unique_key=True,
            )


def _add_nova_plan_run_scopes(
    scopes: dict[tuple[str, str], dict[str, Any]],
    collector: _DeletionCollector,
    *,
    bucket: str,
    bucket_owner: str,
) -> None:
    for row in collector.rows_by_table.get("generated_plan_runs", {}).values():
        if not bucket:
            raise DeletionInventoryIncomplete("Nova plan object storage is not configured")
        run_id = row.get("id")
        try:
            expected_input_key = NovaPlanOnlyDispatcher.input_key(run_id)
            expected_result_key = NovaPlanOnlyDispatcher.result_key(run_id)
        except (TypeError, ValueError) as error:
            raise DeletionInventoryIncomplete("Nova plan run has an invalid object identity") from error
        for field_name, expected_key in (
            ("input_key", expected_input_key),
            ("result_key", expected_result_key),
        ):
            if row.get(field_name) != expected_key:
                raise DeletionInventoryIncomplete("Nova plan object key does not match its run")
            _add_object_scope(
                scopes,
                bucket=bucket,
                key=expected_key,
                owner=bucket_owner,
                version_id=row.get("input_version_id") if field_name == "input_key" else None,
                unique_key=True,
            )
        metadata = row.get("result_metadata")
        build_arn = metadata.get("codebuild_build_arn") if isinstance(metadata, dict) else None
        if isinstance(build_arn, str) and build_arn:
            for key in (
                NovaPlanOnlyDispatcher.build_input_key(build_arn),
                NovaPlanOnlyDispatcher.build_result_key(build_arn),
                NovaPlanOnlyDispatcher.build_source_artifact_key(build_arn),
            ):
                _add_object_scope(
                    scopes,
                    bucket=bucket,
                    key=key,
                    owner=bucket_owner,
                    version_id=None,
                    unique_key=True,
                )


def _add_execution_result_scopes(
    scopes: dict[tuple[str, str], dict[str, Any]],
    collector: _DeletionCollector,
    *,
    bucket: str,
    bucket_owner: str,
) -> None:
    for row in collector.rows_by_table.get("cloud_execution_runs", {}).values():
        evidence = row.get("evidence") if isinstance(row.get("evidence"), dict) else {}
        environment = (
            evidence.get("execution_environment")
            if isinstance(evidence.get("execution_environment"), dict)
            else {}
        )
        result_uri = (
            evidence.get("result_s3_uri")
            or evidence.get("runner_result_s3_uri")
            or environment.get("DAVDEPLOY_EXECUTION_RESULT_S3_URI")
        )
        if not result_uri:
            continue
        parsed = urlsplit(str(result_uri))
        connection_id = environment.get("DAVDEPLOY_CUSTOMER_CONNECTION_ID")
        object_key = parsed.path.lstrip("/")
        # Packaging runs write under their project; the older executor runs do not.
        expected_keys = {
            f"davdeploy/customer/{connection_id}/runs/{row.get('id')}/result.json",
            f"davdeploy/customer/{connection_id}/projects/{row.get('project_id')}/runs/{row.get('id')}/result.json",
        }
        if (
            parsed.scheme != "s3"
            or parsed.netloc != bucket
            or object_key not in expected_keys
            or not connection_id
        ):
            raise DeletionInventoryIncomplete("execution result object is outside its run scope")
        _add_object_scope(
            scopes,
            bucket=bucket,
            key=object_key,
            owner=bucket_owner,
            version_id=None,
            unique_key=True,
        )


def packaged_project_prefixes(collector: _DeletionCollector) -> tuple[str, ...]:
    """Where packaging stored each project's built artifacts and results.

    The folder is named by a connection ID and a project ID that this workspace's own runs
    record, so nothing outside the workspace can match it.
    """
    prefixes: set[str] = set()
    for row in collector.rows_by_table.get("cloud_execution_runs", {}).values():
        evidence = row.get("evidence") if isinstance(row.get("evidence"), dict) else {}
        environment = evidence.get("execution_environment")
        connection_id = environment.get("DAVDEPLOY_CUSTOMER_CONNECTION_ID") if isinstance(environment, dict) else None
        if not connection_id:
            continue
        ids = (str(connection_id), str(row.get("project_id") or ""))
        if not all(_STORAGE_ID.fullmatch(value) for value in ids):
            raise DeletionInventoryIncomplete("packaged artifact folder has an invalid identity")
        prefixes.add(f"davdeploy/customer/{ids[0]}/projects/{ids[1]}/")
    return tuple(sorted(prefixes))


def _add_export_scopes(
    scopes: dict[tuple[str, str], dict[str, Any]],
    collector: _DeletionCollector,
    *,
    organization_id: str,
    bucket: str,
    bucket_owner: str,
) -> None:
    for row in collector.rows_by_table.get("data_lifecycle_requests", {}).values():
        detail = row.get("detail") if isinstance(row.get("detail"), dict) else {}
        export = detail.get("export") if isinstance(detail.get("export"), dict) else {}
        if not export:
            continue
        try:
            expected_key = export_object_key(organization_id, row["id"])
        except (KeyError, TypeError, ValueError) as error:
            raise DeletionInventoryIncomplete("workspace export request identity is invalid") from error
        if export.get("bucket") != bucket or export.get("key") != expected_key:
            raise DeletionInventoryIncomplete("workspace export key does not match its request")
        _add_object_scope(
            scopes,
            bucket=bucket,
            key=expected_key,
            owner=bucket_owner,
            version_id=export.get("version_id"),
            unique_key=True,
        )


def organization_object_scopes(
    collector: _DeletionCollector,
    *,
    organization_id: str,
    include_lifecycle_request_id: str,
) -> tuple[ObjectKeyScope, ...]:
    """Resolve only persisted, versioned objects and deterministic per-run object keys."""
    scopes: dict[tuple[str, str], dict[str, Any]] = {}
    lifecycle_rows = collector.rows_by_table.get("data_lifecycle_requests", {})
    if not any(row.get("id") == include_lifecycle_request_id for row in lifecycle_rows.values()):
        raise DeletionInventoryIncomplete("workspace deletion request is missing from its tenant inventory")
    plan_bucket = os.getenv("DAVDEPLOY_NOVA_PLAN_ARTIFACT_BUCKET", "").strip()
    plan_owner = os.getenv("DAVDEPLOY_NOVA_PLAN_BUCKET_OWNER", "").strip()
    _add_plan_artifact_scopes(
        scopes,
        collector,
        organization_id=organization_id,
        bucket=plan_bucket,
        bucket_owner=plan_owner,
    )
    _add_terraform_state_scopes(
        scopes,
        collector,
        bucket=os.getenv("DAVDEPLOY_TERRAFORM_STATE_BUCKET", "").strip(),
        bucket_owner=plan_owner,
    )
    _add_nova_plan_run_scopes(
        scopes, collector, bucket=plan_bucket, bucket_owner=plan_owner
    )
    _add_execution_result_scopes(
        scopes,
        collector,
        bucket=os.getenv("DAVDEPLOY_CUSTOMER_EXECUTION_STATE_BUCKET", "").strip(),
        bucket_owner=plan_owner,
    )
    _add_export_scopes(
        scopes,
        collector,
        organization_id=organization_id,
        bucket=os.getenv("DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET", "").strip(),
        bucket_owner=os.getenv("DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET_OWNER", "").strip(),
    )
    return tuple(
        ObjectKeyScope(
            bucket=bucket,
            key=key,
            expected_owner=details["owner"],
            recorded_versions=frozenset(details["versions"]),
            unique_key=details["unique_key"],
        )
        for (bucket, key), details in sorted(scopes.items())
    )


def _list_exact_versions(client, scope: ObjectKeyScope) -> tuple[tuple[str, str], ...]:
    found: list[tuple[str, str]] = []
    request: dict[str, Any] = {
        "Bucket": scope.bucket,
        "ExpectedBucketOwner": scope.expected_owner,
        "Prefix": scope.key,
    }
    while True:
        response = client.list_object_versions(**request)
        for version in response.get("Versions", []):
            if version.get("Key") == scope.key:
                found.append((version["VersionId"], "version"))
        for marker in response.get("DeleteMarkers", []):
            if marker.get("Key") == scope.key:
                found.append((marker["VersionId"], "delete-marker"))
        if not response.get("IsTruncated"):
            return tuple(found)
        request["KeyMarker"] = response["NextKeyMarker"]
        if response.get("NextVersionIdMarker"):
            request["VersionIdMarker"] = response["NextVersionIdMarker"]


def delete_verified_organization_objects(
    collector: _DeletionCollector,
    *,
    organization_id: str,
    include_lifecycle_request_id: str,
    s3_client=None,
) -> int:
    scopes = organization_object_scopes(
        collector,
        organization_id=organization_id,
        include_lifecycle_request_id=include_lifecycle_request_id,
    )
    export_bucket = os.getenv("DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET", "").strip()
    package_bucket = os.getenv("DAVDEPLOY_CUSTOMER_EXECUTION_STATE_BUCKET", "").strip()
    packaged = packaged_project_prefixes(collector)
    if packaged and not package_bucket:
        raise DeletionInventoryIncomplete("packaged artifact storage is not configured")
    if not scopes and not packaged and not export_bucket:
        return 0
    client = s3_client or boto3.client("s3")
    removed = _delete_scoped_versions(client, scopes)
    for prefix in packaged:
        removed += _sweep_tenant_prefix(
            client,
            bucket=package_bucket,
            owner=os.getenv("DAVDEPLOY_NOVA_PLAN_BUCKET_OWNER", "").strip(),
            prefix=prefix,
        )
    return removed + _sweep_tenant_prefix(
        client,
        bucket=export_bucket,
        owner=os.getenv("DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET_OWNER", "").strip(),
        prefix=export_tenant_prefix(organization_id),
    )


def _sweep_tenant_prefix(client, *, bucket: str, owner: str, prefix: str) -> int:
    """Remove every version and delete marker under one of the workspace's own prefixes.

    A failed export or build can leave uploaded versions that no row records. Each prefix is
    derived from the workspace's own IDs, so nothing outside the workspace can match it.
    """
    if not bucket:
        return 0
    found = _list_prefix_versions(client, bucket=bucket, owner=owner, prefix=prefix)
    for key, version_id in found:
        client.delete_object(Bucket=bucket, ExpectedBucketOwner=owner, Key=key, VersionId=version_id)
    if _list_prefix_versions(client, bucket=bucket, owner=owner, prefix=prefix):
        raise DeletionInventoryIncomplete("a workspace object version remains after deletion")
    return len(found)


def _list_prefix_versions(client, *, bucket: str, owner: str, prefix: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    request: dict[str, Any] = {"Bucket": bucket, "ExpectedBucketOwner": owner, "Prefix": prefix}
    while True:
        response = client.list_object_versions(**request)
        for item in [*response.get("Versions", []), *response.get("DeleteMarkers", [])]:
            if str(item.get("Key", "")).startswith(prefix):
                found.append((item["Key"], item["VersionId"]))
        if not response.get("IsTruncated"):
            return found
        request["KeyMarker"] = response["NextKeyMarker"]
        if response.get("NextVersionIdMarker"):
            request["VersionIdMarker"] = response["NextVersionIdMarker"]


def _delete_scoped_versions(client, scopes: tuple[ObjectKeyScope, ...]) -> int:
    planned: list[tuple[ObjectKeyScope, tuple[tuple[str, str], ...]]] = []
    for scope in scopes:
        found = _list_exact_versions(client, scope)
        found_versions = frozenset(version_id for version_id, kind in found if kind == "version")
        found_markers = tuple(version_id for version_id, kind in found if kind == "delete-marker")
        if scope.unique_key:
            target_versions = found
        else:
            if found_markers or not found_versions.issubset(scope.recorded_versions):
                raise DeletionInventoryIncomplete("S3 object versions do not match the recorded inventory")
            target_versions = tuple((version_id, "version") for version_id in found_versions)
        planned.append((scope, target_versions))

    removed = 0
    for scope, versions in planned:
        for version_id, _kind in versions:
            client.delete_object(
                Bucket=scope.bucket,
                ExpectedBucketOwner=scope.expected_owner,
                Key=scope.key,
                VersionId=version_id,
            )
            removed += 1
    for scope, _versions in planned:
        remaining = _list_exact_versions(client, scope)
        if remaining:
            raise DeletionInventoryIncomplete("S3 object version remains after deletion")
    return removed


def organization_secret_references(
    collector: _DeletionCollector, *, organization_id: str
) -> tuple[str, ...]:
    """Validate and return only this workspace's managed secret references."""
    prefix = os.getenv(
        "DAVDEPLOY_CONNECTION_SECRET_PREFIX", "davdeploy/customer-connections"
    ).strip("/")
    if not prefix or ".." in prefix.split("/"):
        raise DeletionInventoryIncomplete("workspace secret storage prefix is invalid")
    references: set[str] = set()
    expected_names: list[tuple[str, str]] = []
    for row in collector.rows_by_table.get("cloud_connections", {}).values():
        reference = row.get("external_id_secret_ref")
        if reference:
            expected_names.append(
                (reference, f"{prefix}/{organization_id}/{row.get('id')}/external-id")
            )
    for row in collector.rows_by_table.get("project_push_deploys", {}).values():
        reference = row.get("secret_ref")
        if reference:
            expected_names.append(
                (
                    reference,
                    f"{prefix}/{organization_id}/projects/{row.get('project_id')}/push-webhook",
                )
            )

    for reference, expected_name in expected_names:
        if not isinstance(reference, str) or not expected_name or "None" in expected_name:
            raise DeletionInventoryIncomplete("workspace secret reference is incomplete")
        if reference.startswith("local-encrypted:"):
            continue
        arn_parts = reference.split(":", 5)
        if len(arn_parts) != 6 or arn_parts[2] != "secretsmanager":
            raise DeletionInventoryIncomplete("workspace secret reference is invalid")
        secret_resource = arn_parts[5]
        expected_resource = f"secret:{expected_name}-"
        suffix = secret_resource.removeprefix(expected_resource)
        if (
            not secret_resource.startswith(expected_resource)
            or len(suffix) != 6
            or not suffix.isalnum()
        ):
            raise DeletionInventoryIncomplete("workspace secret is outside its tenant scope")
        references.add(reference)
    return tuple(sorted(references))


def swept_organization_secret_references(
    collector: _DeletionCollector, *, organization_id: str, secrets_client=None
) -> tuple[str, ...]:
    """Managed secrets of connections and projects the workspace ever had, recorded by a row or not.

    A connection disconnected before its ExternalId was deleted on disconnect left a secret no
    row points at. The workspace's own audit events still name every connection and project, and
    each secret's name is derived from that ID, so the lookup never leaves the workspace's prefix.
    """
    prefix = os.getenv(
        "DAVDEPLOY_CONNECTION_SECRET_PREFIX", "davdeploy/customer-connections"
    ).strip("/")
    if not prefix or ".." in prefix.split("/") or not organization_id or "/" in organization_id:
        raise DeletionInventoryIncomplete("workspace secret storage prefix is invalid")
    names: set[str] = set()
    for row in collector.rows_by_table.get("audit_events", {}).values():
        entity_id = row.get("entity_id")
        if not isinstance(entity_id, str) or not entity_id or "/" in entity_id or ".." in entity_id:
            continue
        if row.get("entity_type") == "cloud_connection":
            names.add(f"{prefix}/{organization_id}/{entity_id}/external-id")
        elif row.get("entity_type") == "project":
            names.add(f"{prefix}/{organization_id}/projects/{entity_id}/push-webhook")
    if not names:
        return ()
    client = secrets_client or boto3.client("secretsmanager")
    found: list[str] = []
    for name in sorted(names):
        try:
            secret = client.describe_secret(SecretId=name)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "ResourceNotFoundException":
                continue
            raise
        if secret.get("Name") == name and not secret.get("DeletedDate"):
            found.append(str(secret["ARN"]))
    return tuple(found)


def delete_organization_secret_references(
    references: tuple[str, ...], *, secrets_client=None
) -> int:
    if not references:
        return 0
    client = secrets_client or boto3.client("secretsmanager")
    deleted = 0
    for reference in references:
        try:
            current = client.describe_secret(SecretId=reference)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "ResourceNotFoundException":
                deleted += 1
                continue
            raise
        if current.get("DeletedDate"):
            deleted += 1
            continue
        try:
            client.delete_secret(SecretId=reference, ForceDeleteWithoutRecovery=True)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "ResourceNotFoundException":
                deleted += 1
                continue
            if error.response.get("Error", {}).get("Code") != "InvalidRequestException":
                raise
            current = client.describe_secret(SecretId=reference)
            if not current.get("DeletedDate"):
                raise
        deleted += 1
    return deleted


def delete_organization_rows(
    db: Session,
    *,
    organization_id: str,
    lifecycle_request_id: str,
    claim_token: str,
    s3_client=None,
    secrets_client=None,
) -> dict[str, int]:
    """Delete the inventoried tenant rows in FK-safe order, retaining one redacted tombstone."""
    from davdeploy.models import DataLifecycleRequest, Organization

    organization = db.scalar(
        select(Organization)
        .where(Organization.id == organization_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if organization is None:
        raise DeletionInventoryIncomplete("workspace deletion tombstone is missing")
    tables, collector = collect_organization_rows(db, organization_id)
    secret_references = organization_secret_references(
        collector, organization_id=organization_id
    )
    organization_object_scopes(
        collector,
        organization_id=organization_id,
        include_lifecycle_request_id=lifecycle_request_id,
    )
    secrets = secrets_client or boto3.client("secretsmanager")
    secret_references = tuple(sorted({*secret_references, *swept_organization_secret_references(
        collector, organization_id=organization_id, secrets_client=secrets)}))
    deleted_object_versions = delete_verified_organization_objects(
        collector,
        organization_id=organization_id,
        include_lifecycle_request_id=lifecycle_request_id,
        s3_client=s3_client,
    )
    deleted_secrets = delete_organization_secret_references(secret_references, secrets_client=secrets)
    request_row = db.scalar(
        select(DataLifecycleRequest)
        .where(
            DataLifecycleRequest.id == lifecycle_request_id,
            DataLifecycleRequest.organization_id == organization_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if request_row is None:
        raise DeletionInventoryIncomplete("workspace deletion tombstone is missing")
    current_detail = request_row.detail if isinstance(request_row.detail, dict) else {}
    try:
        claim_expires_at = datetime.fromisoformat(current_detail["claim_expires_at"])
    except (KeyError, TypeError, ValueError):
        claim_expires_at = datetime.min.replace(tzinfo=UTC)
    if current_detail.get("claim_token") != claim_token or claim_expires_at <= datetime.now(UTC):
        db.rollback()
        raise DeletionInventoryIncomplete("workspace deletion claim expired")
    count = 0
    for table in reversed(tables):
        if table.name == "organizations":
            continue
        primary_key = tuple(table.primary_key.columns)
        rows = collector.rows_by_table[table.name]
        if table.name == "data_lifecycle_requests":
            rows = {
                key: row
                for key, row in rows.items()
                if row.get("id") != lifecycle_request_id
            }
        if not rows:
            continue
        keys = tuple(rows)
        predicate = (
            primary_key[0].in_({key[0] for key in keys})
            if len(primary_key) == 1
            else tuple_(*primary_key).in_(keys)
        )
        result = db.execute(table.delete().where(predicate))
        count += int(result.rowcount or 0)
        if db.execute(
            select(func.count()).select_from(table).where(predicate)
        ).scalar_one():
            raise DeletionInventoryIncomplete("a scoped tenant table still contains deleted rows")
    request_row.state = "COMPLETED"
    request_row.requested_by_subject = "deleted-workspace"
    request_row.detail = {
        "scope_version": 1,
        "completed": True,
        "completed_at": datetime.now(UTC).isoformat(),
        "rows_deleted": count,
        "object_versions_deleted": deleted_object_versions,
        "secrets_deleted": deleted_secrets,
        "retained_exceptions": [
            "Customer-owned AWS resources and GitHub App installations remain under customer control.",
            "CloudWatch logs and database backups follow their configured retention periods.",
        ],
    }
    organization.name = f"deleted-{organization_id}"
    remaining = 0
    for table in tables:
        if table.name not in DIRECT_TENANT_TABLES:
            continue
        remaining_query = select(func.count()).select_from(table).where(
            table.c.organization_id == organization_id
        )
        if table.name == "data_lifecycle_requests":
            remaining_query = remaining_query.where(table.c.id != lifecycle_request_id)
        remaining += int(db.execute(remaining_query).scalar_one() or 0)
    if remaining:
        raise DeletionInventoryIncomplete("tenant rows remain after deletion")
    db.commit()
    return {
        "rows_deleted": count,
        "object_versions_deleted": deleted_object_versions,
        "secrets_deleted": deleted_secrets,
    }
