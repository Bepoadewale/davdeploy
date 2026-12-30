from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, datetime

import pytest
from davdeploy.customer_data_exports import (
    DOWNLOAD_URL_SECONDS,
    ExportLimitExceeded,
    build_organization_export,
    create_download_url,
    export_object_key,
    upload_organization_export,
)
from davdeploy.db import make_engine, run_migrations
from davdeploy.models import (
    ApiCredential,
    Environment,
    EnvironmentOutput,
    Organization,
    Project,
    ProjectAppSettings,
    SubscriptionOperationAdmission,
    SupportTicket,
)
from sqlalchemy.orm import sessionmaker

REQUEST_ID = "00000000-0000-4000-8000-000000000001"


class FakeS3:
    def __init__(self) -> None:
        self.body = b""
        self.params = {}

    def put_object(self, **params):
        assert params["ExpectedBucketOwner"] == "123456789012"
        self.params = params
        self.body = params["Body"]
        return {"VersionId": "version-1"}

    def head_object(self, **params):
        assert params["ExpectedBucketOwner"] == "123456789012"
        assert params["VersionId"] == "version-1"
        return {
            "ServerSideEncryption": "AES256",
            "Metadata": self.params["Metadata"],
            "ContentLength": len(self.body),
            "ChecksumSHA256": self.params.get("ChecksumSHA256"),
        }

    def generate_presigned_url(self, operation, *, Params, ExpiresIn):
        assert operation == "get_object"
        assert ExpiresIn == DOWNLOAD_URL_SECONDS
        return "https://exports.example.test/signed"


def export_session():
    engine = make_engine("sqlite+pysqlite:///:memory:")
    run_migrations(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)()


def test_workspace_export_is_tenant_scoped_and_redacts_secrets():
    db = export_session()
    db.add_all(
        [
            Organization(id="org-one", name="One"),
            Organization(id="org-two", name="Two"),
        ]
    )
    db.flush()
    db.add_all(
        [
            Project(id="project-one", organization_id="org-one", name="App"),
            Project(id="project-two", organization_id="org-two", name="Other"),
            ApiCredential(
                id="credential-one",
                organization_id="org-one",
                name="automation",
                token_digest="digest-must-not-leak",
                scopes={"plans": True},
                created_by_subject="admin-one",
            ),
            ProjectAppSettings(
                project_id="project-one",
                organization_id="org-one",
                variables={"PUBLIC_REGION": "us-east-1"},
                secrets=[{"name": "DATABASE_URL", "secret_arn": "arn:example"}],
                updated_by_subject="admin-one",
            ),
            Environment(
                id="environment-one",
                organization_id="org-one",
                project_id="project-one",
                name="production",
                environment_type="production",
                state="ACTIVE",
                desired_state={"database_password": "must-not-leak"},
            ),
            EnvironmentOutput(
                id="output-one",
                organization_id="org-one",
                environment_id="environment-one",
                name="DATABASE_URL",
                output_type="secret_reference",
                value="postgres://private-example",
                sensitive="true",
            ),
            SupportTicket(
                id="ticket-one",
                organization_id="org-one",
                subject="Connection issue",
                body="Please use api_key=must-not-leak to reproduce.",
                created_by_subject="admin-one",
            ),
            SubscriptionOperationAdmission(
                id="admission-one",
                organization_id="org-one",
                metric="plan_generation",
                idempotency_key="customer-supplied-idempotency-value",
                quantity=1,
            ),
        ]
    )
    db.commit()

    encoded = build_organization_export(
        db,
        organization_id="org-one",
        request_id=REQUEST_ID,
        created_at=datetime(2026, 12, 30, tzinfo=UTC),
    )
    document = json.loads(encoded)
    assert document["format_version"] == 1
    assert document["records"]["projects"] == [
        {
            "id": "project-one",
            "organization_id": "org-one",
            "name": "App",
            "repository_url": None,
            "created_at": document["records"]["projects"][0]["created_at"],
        }
    ]
    credential = document["records"]["api_credentials"][0]
    assert credential["token_digest"] == "[REDACTED]"
    settings = document["records"]["project_app_settings"][0]
    assert settings["variables"] == {"PUBLIC_REGION": "us-east-1"}
    assert settings["secrets"] == "[REDACTED]"
    environment = document["records"]["environments"][0]
    assert environment["desired_state"] == {"database_password": "[REDACTED]"}
    assert document["records"]["environment_outputs"][0]["value"] == "[REDACTED]"
    admission = document["records"]["subscription_operation_admissions"][0]
    assert admission["idempotency_key"] == "[REDACTED]"
    assert "digest-must-not-leak" not in encoded.decode()
    assert "arn:example" not in encoded.decode()
    assert "must-not-leak" not in encoded.decode()
    assert "postgres://private-example" not in encoded.decode()
    assert "api_key=must-not-leak" not in encoded.decode()
    assert "customer-supplied-idempotency-value" not in encoded.decode()
    assert "project-two" not in encoded.decode()
    db.close()


def test_export_upload_verifies_encryption_checksum_and_version(monkeypatch):
    db = export_session()
    db.add(Organization(id="org-one", name="One"))
    db.commit()
    client = FakeS3()
    monkeypatch.setenv("DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET", "davdeploy-exports")
    monkeypatch.setenv("DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET_OWNER", "123456789012")

    result = upload_organization_export(
        db,
        organization_id="org-one",
        request_id=REQUEST_ID,
        s3_client=client,
        now=datetime(2026, 12, 30, tzinfo=UTC),
    )

    assert client.params["ServerSideEncryption"] == "AES256"
    assert result["version_id"] == "version-1"
    assert result["sha256"] == client.params["Metadata"]["sha256"]
    assert result["byte_count"] == len(client.body)
    assert result["expires_at"] == "2027-01-06T00:00:00+00:00"
    db.close()


def test_export_object_key_hides_organization_identifier_and_download_is_short_lived():
    key = export_object_key("customer-email@example.test", REQUEST_ID)
    assert "customer-email" not in key
    assert key.endswith(f"/{REQUEST_ID}/workspace-export-v1.json")
    client = FakeS3()
    empty_sha = hashlib.sha256(b"").hexdigest()
    client.params = {
        "Metadata": {"sha256": empty_sha},
        "ChecksumSHA256": base64.b64encode(bytes.fromhex(empty_sha)).decode("ascii"),
    }

    link = create_download_url(
        bucket="davdeploy-exports",
        key=key,
        sha256=empty_sha,
        byte_count=0,
        version_id="version-1",
        expected_bucket_owner="123456789012",
        s3_client=client,
        now=datetime(2026, 12, 30, tzinfo=UTC),
    )
    assert link["url"] == "https://exports.example.test/signed"
    assert link["expires_at"] == "2026-12-30T00:15:00+00:00"


def test_export_stops_before_materializing_more_than_the_row_limit(monkeypatch):
    import davdeploy.customer_data_exports as exports

    db = export_session()
    db.add(Organization(id="org-one", name="One"))
    db.flush()
    db.add(Project(id="project-one", organization_id="org-one", name="App"))
    db.commit()
    monkeypatch.setattr(exports, "MAX_EXPORT_ROWS", 1)

    with pytest.raises(ExportLimitExceeded):
        build_organization_export(db, organization_id="org-one", request_id=REQUEST_ID)
    db.close()


def test_download_link_is_not_created_when_verified_size_changes():
    client = FakeS3()
    client.body = b"longer than the claimed size"
    actual_sha = hashlib.sha256(client.body).hexdigest()
    client.params = {
        "Metadata": {"sha256": actual_sha},
        "ChecksumSHA256": base64.b64encode(bytes.fromhex(actual_sha)).decode("ascii"),
    }

    with pytest.raises(RuntimeError, match="verification failed"):
        create_download_url(
            bucket="davdeploy-exports",
            key="workspace-exports/example/request/workspace-export-v1.json",
            sha256=actual_sha,
            byte_count=1,
            version_id="version-1",
            expected_bucket_owner="123456789012",
            s3_client=client,
        )
