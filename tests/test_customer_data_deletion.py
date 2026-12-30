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
