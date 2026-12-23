from __future__ import annotations

import hashlib
import io
import zipfile
from dataclasses import replace

import pytest
from davdeploy.nova_source_artifact import (
    ArtifactBuildBinding,
    read_bound_source_artifact,
    read_staged_source_artifact,
)


def fixture():
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("index.py", "def handler(event, context): return {}")
    content = stream.getvalue()
    binding = ArtifactBuildBinding(
        organization_id="org", project_id="project", connection_id="connection", revision_id="revision",
        revision_sha256="a" * 64, run_id="run", repository="https://github.com/example/customer",
        source_commit="b" * 40, bucket="trusted-bucket", bucket_owner="123456789012",
        version_id="version-one", artifact_sha256=hashlib.sha256(content).hexdigest(),
    )
    key = f"davdeploy/customer/connection/projects/project/artifacts/{binding.revision_sha256}/run/lambda.zip"
    receipt = {
        "schema_version": "davdeploy.customer_execution_result.v1", "run_id": "run", "phase": "artifact-build",
        "status": "SUCCEEDED", "connection_id": "connection", "project_id": "project",
        "plan_digest": binding.revision_sha256,
        "detail": {"artifact_s3_uri": f"s3://trusted-bucket/{key}", "artifact_sha256": binding.artifact_sha256,
                   "artifact_version_id": "version-one", "source_repository": binding.repository,
                   "artifact_size_bytes": len(content),
                   "source_commit": binding.source_commit, "handler": "index.handler", "runtime": "python3.12"},
    }
    return binding, receipt, content, key


class S3:
    def __init__(self, content, version="version-one"):
        self.content = content
        self.version = version
        self.request = None

    def get_object(self, **kwargs):
        self.request = kwargs
        return {"VersionId": self.version, "ServerSideEncryption": "aws:kms",
                "ContentLength": len(self.content), "Body": io.BytesIO(self.content)}


def test_artifact_reads_exact_version_and_verifies_bytes():
    binding, receipt, content, key = fixture()
    s3 = S3(content)
    artifact = read_bound_source_artifact(s3, binding, receipt)
    assert artifact.content == content
    assert s3.request == {"Bucket": "trusted-bucket", "Key": key,
                          "VersionId": "version-one", "ExpectedBucketOwner": "123456789012"}


@pytest.mark.parametrize("field,value", [("project_id", "another-project"), ("revision_sha256", "c" * 64),
                                          ("source_commit", "c" * 40), ("version_id", "null")])
def test_artifact_rejects_cross_scope_and_mutable_version(field, value):
    binding, receipt, content, _ = fixture()
    s3 = S3(content)
    with pytest.raises(ValueError):
        read_bound_source_artifact(s3, replace(binding, **{field: value}), receipt)
    assert s3.request is None


def test_artifact_rejects_changed_bytes_and_object_version():
    binding, receipt, content, _ = fixture()
    with pytest.raises(ValueError, match="content"):
        read_bound_source_artifact(S3(content + b"tampered"), binding, receipt)
    with pytest.raises(ValueError, match="version"):
        read_bound_source_artifact(S3(content, "another-version"), binding, receipt)


def test_artifact_rejects_forged_source_receipt_before_s3_read():
    binding, receipt, content, _ = fixture()
    receipt["detail"]["source_repository"] = "https://github.com/other/customer"
    s3 = S3(content)
    with pytest.raises(ValueError, match="receipt"):
        read_bound_source_artifact(s3, binding, receipt)
    assert s3.request is None


@pytest.mark.parametrize("filename,source", [
    ("app.py", "from flask import Flask\napp = Flask(__name__)\n"),
    ("index.py", "def other(event, context): return {}\n"),
    ("index.py", "def handler(:\n"),
])
def test_artifact_rejects_missing_or_invalid_lambda_entrypoint(filename, source):
    binding, receipt, _, _ = fixture()
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(filename, source)
    content = stream.getvalue()
    digest = hashlib.sha256(content).hexdigest()
    binding = replace(binding, artifact_sha256=digest)
    receipt["detail"]["artifact_sha256"] = digest
    receipt["detail"]["artifact_size_bytes"] = len(content)
    with pytest.raises(ValueError, match="entrypoint|index.handler"):
        read_bound_source_artifact(S3(content), binding, receipt)


def test_staged_artifact_reader_binds_exact_encrypted_build_copy():
    binding, receipt, content, _key = fixture()
    build_arn = "arn:aws:codebuild:us-east-1:123456789012:build/davdeploy-nova-plan-only:build-1"
    staged_key = f"plans/nova-generated/builds/{build_arn}/source-artifact.zip"

    class StagedS3:
        request = None

        def get_object(self, **kwargs):
            self.request = kwargs
            return {
                "VersionId": "staged-version-1",
                "ServerSideEncryption": "aws:kms",
                "SSEKMSKeyId": "arn:aws:kms:us-east-1:123456789012:key/12345678-1234-1234-1234-123456789012",
                "BucketKeyEnabled": True,
                "ContentLength": len(content),
                "Metadata": {
                    "davdeploy-run-id": "plan-run-1",
                    "davdeploy-source-artifact-sha256": binding.artifact_sha256,
                },
                "Body": io.BytesIO(content),
            }

    s3 = StagedS3()
    artifact = read_staged_source_artifact(
        s3,
        binding,
        receipt,
        {
            "bucket": "davdeploy-tfplans-123456789012",
            "key": staged_key,
            "version_id": "staged-version-1",
            "sha256": binding.artifact_sha256,
            "size_bytes": len(content),
        },
        expected_bucket="davdeploy-tfplans-123456789012",
        expected_bucket_owner="123456789012",
        expected_kms_key_arn="arn:aws:kms:us-east-1:123456789012:key/12345678-1234-1234-1234-123456789012",
        run_id="plan-run-1",
        build_arn=build_arn,
    )

    assert artifact.content == content
    assert artifact.sha256 == binding.artifact_sha256
    assert s3.request == {
        "Bucket": "davdeploy-tfplans-123456789012",
        "Key": staged_key,
        "VersionId": "staged-version-1",
        "ExpectedBucketOwner": "123456789012",
    }


def test_staged_artifact_reader_rejects_another_build_or_key_without_reading():
    binding, receipt, content, _key = fixture()

    class UnusedS3:
        def get_object(self, **_kwargs):
            pytest.fail("an invalid staged source binding must fail before S3 access")

    with pytest.raises(ValueError, match="binding"):
        read_staged_source_artifact(
            UnusedS3(), binding, receipt,
            {
                "bucket": "davdeploy-tfplans-123456789012",
                "key": "plans/nova-generated/builds/other/source-artifact.zip",
                "version_id": "staged-version-1",
                "sha256": binding.artifact_sha256,
                "size_bytes": len(content),
            },
            expected_bucket="davdeploy-tfplans-123456789012",
            expected_bucket_owner="123456789012",
            expected_kms_key_arn="arn:aws:kms:us-east-1:123456789012:key/12345678-1234-1234-1234-123456789012",
            run_id="plan-run-1",
            build_arn="arn:aws:codebuild:us-east-1:123456789012:build/davdeploy-nova-plan-only:build-1",
        )
