from __future__ import annotations

from datetime import UTC, datetime, timedelta

from davdeploy.customer_data_deletion import (
    _DeletionCollector,
    delete_organization_rows,
    delete_organization_secret_references,
    delete_verified_organization_objects,
    organization_secret_references,
)
from davdeploy.db import make_engine, run_migrations
from davdeploy.generated_plan_artifacts import S3GeneratedPlanArtifactStore
from davdeploy.models import (
    AuditEvent,
    Base,
    DataLifecycleRequest,
    Organization,
    ProductUser,
    Project,
    SupportTicket,
)
from sqlalchemy.orm import sessionmaker


class FakeVersionedS3:
    def __init__(self, versions: dict[tuple[str, str], list[tuple[str, str]]]):
        self.versions = versions
        self.deleted: list[tuple[str, str, str]] = []

    def list_object_versions(self, *, Bucket, ExpectedBucketOwner, Prefix, **_kwargs):
        assert ExpectedBucketOwner == "123456789012"
        matching = self.versions.get((Bucket, Prefix), [])
        versions = [
            {"Key": Prefix, "VersionId": version_id}
            for version_id, kind in matching
            if kind == "version"
        ]
        markers = [
            {"Key": Prefix, "VersionId": version_id}
            for version_id, kind in matching
            if kind == "delete-marker"
        ]
        return {"Versions": versions, "DeleteMarkers": markers, "IsTruncated": False}

    def delete_object(self, *, Bucket, ExpectedBucketOwner, Key, VersionId):
        assert ExpectedBucketOwner == "123456789012"
        identity = (Bucket, Key)
        self.versions[identity] = [
            item for item in self.versions.get(identity, []) if item[0] != VersionId
        ]
        self.deleted.append((Bucket, Key, VersionId))
        return {}


class FakeSecretsManager:
    def __init__(self):
        self.deleted: list[str] = []

    def delete_secret(self, *, SecretId, ForceDeleteWithoutRecovery):
        assert ForceDeleteWithoutRecovery is True
        self.deleted.append(SecretId)

    def describe_secret(self, *, SecretId):
        assert SecretId.startswith("arn:aws:secretsmanager:")
        return {}


class FakePrefixS3:
    """Versions as (key, version_id, kind); lists by prefix as S3 does."""

    def __init__(self, items: list[tuple[str, str, str]], keep: frozenset[str] = frozenset()):
        self.items, self.keep, self.deleted = list(items), keep, []

    def list_object_versions(self, *, Bucket, ExpectedBucketOwner, Prefix, **_kwargs):
        assert ExpectedBucketOwner == "123456789012"
        matching = [item for item in self.items if item[0].startswith(Prefix)]
        return {"Versions": [{"Key": k, "VersionId": v} for k, v, kind in matching if kind == "version"],
                "DeleteMarkers": [{"Key": k, "VersionId": v} for k, v, kind in matching if kind == "marker"],
                "IsTruncated": False}

    def delete_object(self, *, Bucket, ExpectedBucketOwner, Key, VersionId):
        self.deleted.append((Key, VersionId))
        if VersionId not in self.keep:
            self.items = [item for item in self.items if (item[0], item[1]) != (Key, VersionId)]
        return {}


class FakeListingSecrets(FakeSecretsManager):
    """Secrets that exist, by name; describe_secret raises ResourceNotFound for any other."""

    def __init__(self, names: list[str]):
        super().__init__()
        self.names, self.described = names, []

    def describe_secret(self, *, SecretId):
        from botocore.exceptions import ClientError

        self.described.append(SecretId)
        if SecretId.startswith("arn:"):
            return {}
        if SecretId not in self.names:
            raise ClientError({"Error": {"Code": "ResourceNotFoundException"}}, "DescribeSecret")
        return {"Name": SecretId, "ARN": f"arn:aws:secretsmanager:us-east-1:123456789012:secret:{SecretId}-AbCdEf"}


def test_delete_workspace_removes_rows_and_keeps_only_anonymized_tombstone(monkeypatch):
    engine = make_engine("sqlite+pysqlite:///:memory:")
    run_migrations(engine)
    db = sessionmaker(bind=engine, expire_on_commit=False)()
    db.add_all(
        [
            Organization(id="org-delete", name="Delete me"),
            Organization(id="org-keep", name="Keep me"),
        ]
    )
    db.flush()
    db.add_all(
        [
            ProductUser(
                id="user-delete",
                organization_id="org-delete",
                subject="delete-user@example.test",
                role="administrator",
            ),
            ProductUser(
                id="user-keep",
                organization_id="org-keep",
                subject="keep-user@example.test",
                role="administrator",
            ),
            Project(id="project-delete", organization_id="org-delete", name="delete-app"),
            SupportTicket(
                id="ticket-delete",
                organization_id="org-delete",
                subject="Support request",
                body="private request detail",
                created_by_subject="delete-user@example.test",
            ),
            AuditEvent(
                id="audit-delete",
                organization_id="org-delete",
                actor_subject="delete-user@example.test",
                action="workspace.changed",
                entity_type="workspace",
                entity_id="org-delete",
                detail={"private": "value"},
            ),
        ]
    )
    request_id = "00000000-0000-4000-8000-000000000001"
    db.add(
        DataLifecycleRequest(
            id=request_id,
            organization_id="org-delete",
            request_type="DELETE",
            state="PROCESSING",
            requested_by_subject="delete-user@example.test",
            detail={
                "claim_token": "worker-claim",
                "claim_expires_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
            },
        )
    )
    db.commit()
    monkeypatch.setenv("DAVDEPLOY_NOVA_PLAN_ARTIFACT_BUCKET", "plan-artifacts")
    monkeypatch.setenv("DAVDEPLOY_NOVA_PLAN_BUCKET_OWNER", "123456789012")
    monkeypatch.setenv("DAVDEPLOY_TERRAFORM_STATE_BUCKET", "terraform-state")
    monkeypatch.setenv("DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET", "customer-exports")
    monkeypatch.setenv("DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET_OWNER", "123456789012")

    deleted = delete_organization_rows(
        db,
        organization_id="org-delete",
        lifecycle_request_id=request_id,
        claim_token="worker-claim",
        s3_client=FakePrefixS3([]),
        secrets_client=FakeListingSecrets([]),
    )

    assert deleted == {
        "rows_deleted": 4,
        "object_versions_deleted": 0,
        "secrets_deleted": 0,
    }
    assert db.get(Organization, "org-delete").name == "deleted-org-delete"
    assert db.get(ProductUser, "user-delete") is None
    assert db.get(Project, "project-delete") is None
    assert db.get(SupportTicket, "ticket-delete") is None
    assert db.get(AuditEvent, "audit-delete") is None
    assert db.get(ProductUser, "user-keep") is not None
    tombstone = db.get(DataLifecycleRequest, request_id)
    assert tombstone.state == "COMPLETED"
    assert tombstone.requested_by_subject == "deleted-workspace"
    assert "delete-user@example.test" not in str(tombstone.detail)
    db.close()
    engine.dispose()


def test_versioned_object_cleanup_removes_all_versions_for_validated_tenant_key(monkeypatch):
    tables = tuple(Base.metadata.sorted_tables)
    collector = _DeletionCollector.for_tables(tables)
    request_id = "00000000-0000-4000-8000-000000000001"
    collector.rows_by_table["data_lifecycle_requests"][(request_id,)] = {"id": request_id}
    artifact_id = "00000000-0000-4000-8000-000000000002"
    artifact_key = S3GeneratedPlanArtifactStore._key(
        "org-one", "project-one", "revision-one", "run-one", "a" * 64
    )
    collector.rows_by_table["generated_plan_artifacts"][(artifact_id,)] = {
        "id": artifact_id,
        "organization_id": "org-one",
        "project_id": "project-one",
        "revision_id": "revision-one",
        "run_id": "run-one",
        "saved_plan_sha256": "a" * 64,
        "artifact_bucket": "plan-artifacts",
        "artifact_key": artifact_key,
        "artifact_version_id": "current-version",
        "workspace_artifact_bucket": None,
        "workspace_artifact_key": None,
        "workspace_artifact_version_id": None,
    }
    s3 = FakeVersionedS3(
        {
            ("plan-artifacts", artifact_key): [
                ("current-version", "version"),
                ("old-version", "version"),
                ("old-marker", "delete-marker"),
            ]
        }
    )
    monkeypatch.setenv("DAVDEPLOY_NOVA_PLAN_ARTIFACT_BUCKET", "plan-artifacts")
    monkeypatch.setenv("DAVDEPLOY_NOVA_PLAN_BUCKET_OWNER", "123456789012")
    monkeypatch.setenv("DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET", "customer-exports")
    monkeypatch.setenv("DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET_OWNER", "123456789012")

    removed = delete_verified_organization_objects(
        collector,
        organization_id="org-one",
        include_lifecycle_request_id=request_id,
        s3_client=s3,
    )

    assert removed == 3
    assert s3.deleted == [
        ("plan-artifacts", artifact_key, "current-version"),
        ("plan-artifacts", artifact_key, "old-version"),
        ("plan-artifacts", artifact_key, "old-marker"),
    ]


def test_secret_cleanup_is_limited_to_references_owned_by_the_workspace():
    collector = _DeletionCollector.for_tables(tuple(Base.metadata.sorted_tables))
    reference = (
        "arn:aws:secretsmanager:us-east-1:123456789012:secret:"
        "davdeploy/customer-connections/org-one/connection-one/external-id-a1B2c3"
    )
    collector.rows_by_table["cloud_connections"][("connection-one",)] = {
        "id": "connection-one",
        "external_id_secret_ref": reference,
    }

    references = organization_secret_references(collector, organization_id="org-one")
    secrets = FakeSecretsManager()

    assert references == (reference,)
    assert delete_organization_secret_references(references, secrets_client=secrets) == 1
    assert secrets.deleted == [reference]


def test_the_export_sweep_removes_unrecorded_versions_under_the_tenant_prefix_only(monkeypatch):
    """Live drill: three versions from a failed export stayed after a COMPLETED deletion."""
    from davdeploy.customer_data_deletion import _sweep_tenant_prefix
    from davdeploy.customer_data_exports import export_tenant_prefix

    mine, other = export_tenant_prefix("org-delete"), export_tenant_prefix("org-keep")
    s3 = FakePrefixS3([(f"{mine}failed/workspace-export-v1.json", "v1", "version"),
                       (f"{mine}failed/workspace-export-v1.json", "v2", "version"),
                       (f"{mine}failed/workspace-export-v1.json", "m1", "marker"),
                       (f"{other}kept/workspace-export-v1.json", "v9", "version")])
    removed = _sweep_tenant_prefix(s3, bucket="customer-exports", owner="123456789012", prefix=mine)
    assert removed == 3
    assert s3.items == [(f"{other}kept/workspace-export-v1.json", "v9", "version")]


def test_the_export_sweep_fails_closed_when_a_version_survives():
    import pytest
    from davdeploy.customer_data_deletion import DeletionInventoryIncomplete, _sweep_tenant_prefix
    from davdeploy.customer_data_exports import export_tenant_prefix

    prefix = export_tenant_prefix("org-delete")
    s3 = FakePrefixS3([(f"{prefix}x/workspace-export-v1.json", "v1", "version")], keep=frozenset({"v1"}))
    with pytest.raises(DeletionInventoryIncomplete):
        _sweep_tenant_prefix(s3, bucket="customer-exports", owner="123456789012", prefix=prefix)


def test_the_secret_sweep_finds_unrecorded_secrets_of_this_workspace_only():
    """Live drill: a connection disconnected before #985 left its ExternalId with no row pointing at it."""
    from davdeploy.customer_data_deletion import swept_organization_secret_references

    collector = _DeletionCollector(rows_by_table={}, primary_keys={})
    collector.rows_by_table["audit_events"] = {
        ("a1",): {"entity_type": "cloud_connection", "entity_id": "conn-gone"},
        ("a2",): {"entity_type": "cloud_connection", "entity_id": "conn-never-had-a-secret"},
        ("a3",): {"entity_type": "project", "entity_id": "p-1"},
        ("a4",): {"entity_type": "cloud_connection", "entity_id": "../org-keep/conn-4"},
        ("a5",): {"entity_type": "workspace", "entity_id": "org-delete"},
    }
    secrets = FakeListingSecrets([
        "davdeploy/customer-connections/org-delete/conn-gone/external-id",
        "davdeploy/customer-connections/org-delete/projects/p-1/push-webhook",
        "davdeploy/customer-connections/org-keep/conn-4/external-id",
    ])
    found = swept_organization_secret_references(collector, organization_id="org-delete", secrets_client=secrets)
    assert [arn.split(":secret:")[1] for arn in found] == [
        "davdeploy/customer-connections/org-delete/conn-gone/external-id-AbCdEf",
        "davdeploy/customer-connections/org-delete/projects/p-1/push-webhook-AbCdEf",
    ]
    assert all(name.startswith("davdeploy/customer-connections/org-delete/") for name in secrets.described)


def _packaging_run(run_id: str, key: str, *, project: str = "project-one", connection: str = "conn-one") -> dict:
    return {"id": run_id, "project_id": project, "evidence": {
        "result_s3_uri": f"s3://state-bucket/{key}",
        "execution_environment": {"DAVDEPLOY_CUSTOMER_CONNECTION_ID": connection}}}


def _deletion_env(monkeypatch):
    monkeypatch.setenv("DAVDEPLOY_CUSTOMER_EXECUTION_STATE_BUCKET", "state-bucket")
    monkeypatch.setenv("DAVDEPLOY_NOVA_PLAN_BUCKET_OWNER", "123456789012")
    monkeypatch.delenv("DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET", raising=False)
    collector = _DeletionCollector.for_tables(tuple(Base.metadata.sorted_tables))
    collector.rows_by_table["data_lifecycle_requests"][("request-one",)] = {"id": "request-one"}
    return collector


def test_a_workspace_that_packaged_an_app_loses_its_results_and_artifacts(monkeypatch):
    """Live drill: every workspace with a packaging run failed DELETE_INVENTORY_INCOMPLETE."""
    collector = _deletion_env(monkeypatch)
    mine = "davdeploy/customer/conn-one/projects/project-one"
    runs = collector.rows_by_table["cloud_execution_runs"]
    runs[("run-one",)] = _packaging_run("run-one", f"{mine}/runs/run-one/result.json")
    runs[("run-two",)] = _packaging_run("run-two", "davdeploy/customer/conn-one/runs/run-two/result.json")
    others = [("davdeploy/customer/conn-one/projects/project-one-b/artifacts/d/r/site.tar", "v8", "version"),
              ("davdeploy/customer/conn-two/projects/project-one/artifacts/d/r/site.tar", "v9", "version")]
    s3 = FakePrefixS3([(f"{mine}/runs/run-one/result.json", "v1", "version"),
                       ("davdeploy/customer/conn-one/runs/run-two/result.json", "v2", "version"),
                       (f"{mine}/artifacts/digest/run-one/site.tar", "v3", "version"),
                       (f"{mine}/artifacts/digest/run-one/site.tar", "m1", "marker"), *others])
    removed = delete_verified_organization_objects(
        collector, organization_id="org-one", include_lifecycle_request_id="request-one", s3_client=s3)
    assert removed == 4
    assert s3.items == others


def test_a_packaging_result_outside_its_own_project_still_blocks_deletion(monkeypatch):
    import pytest
    from davdeploy.customer_data_deletion import DeletionInventoryIncomplete

    for project, key in (("project-one", "davdeploy/customer/conn-one/projects/project-two/runs/run-one/result.json"),
                         ("../project", "davdeploy/customer/conn-one/projects/../project/runs/run-one/result.json")):
        collector = _deletion_env(monkeypatch)
        collector.rows_by_table["cloud_execution_runs"][("run-one",)] = _packaging_run("run-one", key, project=project)
        s3 = FakePrefixS3([(key, "v1", "version")])
        with pytest.raises(DeletionInventoryIncomplete):
            delete_verified_organization_objects(
                collector, organization_id="org-one", include_lifecycle_request_id="request-one", s3_client=s3)
        assert s3.deleted == []
