"""Read one immutable Lambda artifact after the control plane verifies its build run.

The binding must come from a successful, tenant-scoped durable build record. It
must never be constructed from model output or an unauthenticated request. The
hosted Nova worker is not connected to this reader yet.
"""
from __future__ import annotations

import ast
import hashlib
import io
import re
import zipfile
from dataclasses import dataclass
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from davdeploy.generated_terraform_plan import MAX_LAMBDA_ARTIFACT_BYTES, LambdaSourceArtifact


@dataclass(frozen=True)
class ArtifactBuildBinding:
    organization_id: str
    project_id: str
    connection_id: str
    revision_id: str
    revision_sha256: str
    run_id: str
    repository: str
    source_commit: str
    bucket: str
    bucket_owner: str
    version_id: str
    artifact_sha256: str


def read_bound_source_artifact(
    s3: Any, binding: ArtifactBuildBinding, receipt: dict[str, Any],
) -> LambdaSourceArtifact:
    """Read the exact version and verify its receipt, tenant scope and bytes."""
    _validate_binding(binding, receipt)
    key = (f"davdeploy/customer/{binding.connection_id}/projects/{binding.project_id}/"
           f"artifacts/{binding.revision_sha256}/{binding.run_id}/lambda.zip")
    try:
        response = s3.get_object(Bucket=binding.bucket, Key=key, VersionId=binding.version_id,
                                 ExpectedBucketOwner=binding.bucket_owner)
        if not _valid_artifact_response(response, binding.version_id):
            raise ValueError("source artifact version or metadata is invalid")
        content = response["Body"].read(MAX_LAMBDA_ARTIFACT_BYTES + 1)
    except (BotoCoreError, ClientError, OSError, KeyError, TypeError, AttributeError) as error:
        raise ValueError("source artifact could not be read safely") from error
    if (not isinstance(content, bytes) or len(content) != response["ContentLength"]
            or receipt["detail"].get("artifact_size_bytes") != len(content)
            or hashlib.sha256(content).hexdigest() != binding.artifact_sha256
            or not zipfile.is_zipfile(io.BytesIO(content))):
        raise ValueError("source artifact content failed verification")
    _validate_entrypoint(content)
    return LambdaSourceArtifact(
        revision_id=binding.revision_id, source_commit=binding.source_commit,
        sha256=binding.artifact_sha256, content=content,
    )


def _validate_entrypoint(content: bytes) -> None:
    """Check the narrow packaging contract; this does not prove application behavior."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = [item for item in archive.infolist() if item.filename == "index.py"]
            if len(entries) != 1 or entries[0].file_size > 1024 * 1024:
                raise ValueError("source artifact requires one bounded index.py entrypoint")
            source = archive.read(entries[0])
        module = ast.parse(source, filename="index.py")
    except (zipfile.BadZipFile, RuntimeError, OSError, SyntaxError, ValueError) as error:
        raise ValueError("source artifact entrypoint is invalid") from error
    if not any(isinstance(node, ast.FunctionDef) and node.name == "handler" for node in module.body):
        raise ValueError("source artifact must define index.handler")


def _valid_artifact_response(response: Any, version_id: str) -> bool:
    if not isinstance(response, dict):
        return False
    length = response.get("ContentLength")
    return (
        response.get("VersionId") == version_id
        and response.get("ServerSideEncryption") in {"AES256", "aws:kms", "aws:kms:dsse"}
        and isinstance(length, int) and not isinstance(length, bool)
        and 0 < length <= MAX_LAMBDA_ARTIFACT_BYTES
    )


def _validate_binding(binding: ArtifactBuildBinding, receipt: dict[str, Any]) -> None:
    if not isinstance(binding, ArtifactBuildBinding) or not isinstance(receipt, dict):
        raise TypeError("source artifact binding is invalid")
    identifiers = (binding.organization_id, binding.project_id, binding.connection_id,
                   binding.revision_id, binding.run_id)
    if not all(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", value)
               for value in identifiers):
        raise ValueError("source artifact scope is invalid")
    if not _valid_artifact_identity(binding):
        raise ValueError("source artifact identity is invalid")
    key = (f"davdeploy/customer/{binding.connection_id}/projects/{binding.project_id}/"
           f"artifacts/{binding.revision_sha256}/{binding.run_id}/lambda.zip")
    expected = {
        "schema_version": "davdeploy.customer_execution_result.v1", "run_id": binding.run_id,
        "phase": "artifact-build", "status": "SUCCEEDED", "connection_id": binding.connection_id,
        "project_id": binding.project_id, "plan_digest": binding.revision_sha256,
    }
    detail = receipt.get("detail")
    expected_detail = {
        "artifact_s3_uri": f"s3://{binding.bucket}/{key}", "artifact_sha256": binding.artifact_sha256,
        "artifact_version_id": binding.version_id, "source_repository": binding.repository,
        "source_commit": binding.source_commit, "handler": "index.handler", "runtime": "python3.12",
    }
    if (not isinstance(detail, dict) or any(receipt.get(key) != value for key, value in expected.items())
            or any(detail.get(key) != value for key, value in expected_detail.items())):
        raise ValueError("source artifact receipt does not match the durable build")


def _valid_artifact_identity(binding: ArtifactBuildBinding) -> bool:
    patterns = (
        (binding.revision_sha256, r"[a-f0-9]{64}"), (binding.artifact_sha256, r"[a-f0-9]{64}"),
        (binding.source_commit, r"[a-f0-9]{40}"), (binding.bucket_owner, r"[0-9]{12}"),
        (binding.bucket, r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]"),
        (binding.repository, r"https://github\.com/[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*"),
    )
    return (all(isinstance(value, str) and re.fullmatch(pattern, value) for value, pattern in patterns)
            and isinstance(binding.version_id, str) and binding.version_id not in {"", "null"})
