"""Read one immutable Lambda artifact after the control plane verifies its build run.

The binding must come from a successful, tenant-scoped durable build record. It
must never be constructed from model output or an unauthenticated request. The
hosted Nova worker verifies the original immutable object, stages a build-scoped
copy, and verifies that exact encrypted copy before planning.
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

from davdeploy.container_image_archive import MAX_IMAGE_ARCHIVE_BYTES
from davdeploy.generated_terraform_plan import MAX_LAMBDA_ARTIFACT_BYTES, LambdaSourceArtifact
from davdeploy.nova_container_blueprint import ContainerImageBinding
from davdeploy.nova_static_site_blueprint import StaticSiteBinding
from davdeploy.static_site_archive import MAX_SITE_ARCHIVE_BYTES

_CONTAINER_IMAGE_FIELDS = {"manifest_digest", "container_port", "health_path"}
# Present only when the image names a background worker command.
_OPTIONAL_CONTAINER_IMAGE_FIELDS = {"worker_command", "runtime_capabilities"}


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


def source_artifact_document_parts(
    document: object,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Return the binding and receipt only for the exact durable envelope shape."""
    if not isinstance(document, dict) or set(document) != {"binding", "receipt"}:
        return None
    binding = document.get("binding")
    receipt = document.get("receipt")
    if not isinstance(binding, dict) or not isinstance(receipt, dict):
        return None
    return binding, receipt


def is_container_receipt(receipt: object) -> bool:
    """An image build's receipt names its verified image; a Lambda build's never does."""
    detail = receipt.get("detail") if isinstance(receipt, dict) else None
    return isinstance(detail, dict) and "container_image" in detail


def is_static_site_receipt(receipt: object) -> bool:
    """A site build's receipt names its verified site; no other build's does."""
    detail = receipt.get("detail") if isinstance(receipt, dict) else None
    return isinstance(detail, dict) and "static_site" in detail


def is_packaged_receipt(receipt: object) -> bool:
    """Built by an isolated builder (an image or a site), never a Lambda package."""
    return is_container_receipt(receipt) or is_static_site_receipt(receipt)


def _refuse_non_lambda(receipt: dict[str, Any]) -> None:
    if is_container_receipt(receipt):
        raise ValueError("a container image is not a Lambda source artifact")
    if is_static_site_receipt(receipt):
        raise ValueError("a static site is not a Lambda source artifact")


def static_site_binding(binding: ArtifactBuildBinding, receipt: dict[str, Any]) -> StaticSiteBinding:
    """The site facts the control plane itself verified when the build completed."""
    _validate_binding(binding, receipt)
    if not is_static_site_receipt(receipt):
        raise ValueError("source artifact is not a static site")
    return StaticSiteBinding.from_receipt(receipt["detail"]["static_site"])


def _artifact_key(binding: ArtifactBuildBinding, receipt: dict[str, Any]) -> str:
    name = ("image.tar" if is_container_receipt(receipt)
            else "site.tar" if is_static_site_receipt(receipt) else "lambda.zip")
    return (f"davdeploy/customer/{binding.connection_id}/projects/{binding.project_id}/"
            f"artifacts/{binding.revision_sha256}/{binding.run_id}/{name}")


def container_image_binding(binding: ArtifactBuildBinding, receipt: dict[str, Any]) -> ContainerImageBinding:
    """The image facts the control plane itself verified when the build completed."""
    _validate_binding(binding, receipt)
    image = receipt["detail"]["container_image"]
    return _image_binding(image)


def _image_binding(image: dict[str, Any]) -> ContainerImageBinding:
    command = image.get("worker_command")
    capabilities = image.get("runtime_capabilities", [])
    return ContainerImageBinding(
        manifest_digest=image["manifest_digest"], container_port=image["container_port"],
        health_path=image["health_path"], worker_command=tuple(command) if isinstance(command, list) else command,
        runtime_capabilities=tuple(capabilities) if isinstance(capabilities, list) else capabilities,
    )


def container_image_evidence(binding: ArtifactBuildBinding, receipt: dict[str, Any]) -> dict[str, Any]:
    """The exact image archive the plan approves; apply restores only this version."""
    image = container_image_binding(binding, receipt)
    size_bytes = receipt["detail"].get("artifact_size_bytes")
    if type(size_bytes) is not int or not 0 < size_bytes <= MAX_IMAGE_ARCHIVE_BYTES:
        raise ValueError("container image size evidence is invalid")
    return {
        "build_run_id": binding.run_id,
        "repository": binding.repository,
        "source_commit": binding.source_commit,
        "revision_id": binding.revision_id,
        "revision_sha256": binding.revision_sha256,
        "bucket": binding.bucket,
        "bucket_owner": binding.bucket_owner,
        "key": _artifact_key(binding, receipt),
        "version_id": binding.version_id,
        "artifact_sha256": binding.artifact_sha256,
        "artifact_size_bytes": size_bytes,
        "manifest_digest": image.manifest_digest,
    }


def check_bound_container_image(s3: Any, binding: ArtifactBuildBinding, receipt: dict[str, Any]) -> None:
    """Confirm the exact verified version still exists; apply re-verifies its bytes."""
    evidence = container_image_evidence(binding, receipt)
    try:
        response = s3.head_object(Bucket=binding.bucket, Key=evidence["key"], VersionId=binding.version_id,
                                  ExpectedBucketOwner=binding.bucket_owner)
    except (BotoCoreError, ClientError, OSError, TypeError) as error:
        raise ValueError("container image could not be read safely") from error
    if (not isinstance(response, dict) or response.get("VersionId") != binding.version_id
            or response.get("ContentLength") != evidence["artifact_size_bytes"]):
        raise ValueError("container image version no longer matches its verified build")


def static_site_evidence(binding: ArtifactBuildBinding, receipt: dict[str, Any]) -> dict[str, Any]:
    """The exact site archive the plan approves; apply restores and publishes only this version."""
    site = static_site_binding(binding, receipt)
    size_bytes = receipt["detail"].get("artifact_size_bytes")
    if type(size_bytes) is not int or not 0 < size_bytes <= MAX_SITE_ARCHIVE_BYTES:
        raise ValueError("static site size evidence is invalid")
    return {
        "build_run_id": binding.run_id,
        "repository": binding.repository,
        "source_commit": binding.source_commit,
        "revision_id": binding.revision_id,
        "revision_sha256": binding.revision_sha256,
        "bucket": binding.bucket,
        "bucket_owner": binding.bucket_owner,
        "key": _artifact_key(binding, receipt),
        "version_id": binding.version_id,
        "artifact_sha256": binding.artifact_sha256,
        "artifact_size_bytes": size_bytes,
        "manifest_digest": site.manifest_digest,
        "index_sha256": site.index_sha256,
    }


def check_bound_static_site(s3: Any, binding: ArtifactBuildBinding, receipt: dict[str, Any]) -> None:
    """Confirm the exact verified site version still exists; apply re-verifies its bytes."""
    size = static_site_evidence(binding, receipt)["artifact_size_bytes"]
    try:
        response = s3.head_object(Bucket=binding.bucket, Key=_artifact_key(binding, receipt),
                                  VersionId=binding.version_id, ExpectedBucketOwner=binding.bucket_owner)
    except (BotoCoreError, ClientError, OSError, TypeError) as error:
        raise ValueError("static site could not be read safely") from error
    if (not isinstance(response, dict) or response.get("VersionId") != binding.version_id
            or response.get("ContentLength") != size):
        raise ValueError("static site version no longer matches its verified build")


def read_bound_source_artifact(
    s3: Any, binding: ArtifactBuildBinding, receipt: dict[str, Any],
) -> LambdaSourceArtifact:
    """Read the exact version and verify its receipt, tenant scope and bytes."""
    _validate_binding(binding, receipt)
    _refuse_non_lambda(receipt)
    key = (f"davdeploy/customer/{binding.connection_id}/projects/{binding.project_id}/"
           f"artifacts/{binding.revision_sha256}/{binding.run_id}/lambda.zip")
    try:
        response = s3.get_object(Bucket=binding.bucket, Key=key, VersionId=binding.version_id,
                                 ExpectedBucketOwner=binding.bucket_owner)
        if not _valid_artifact_response(response, binding.version_id):
            raise ValueError("source artifact version or metadata is invalid")
        body = response["Body"]
        try:
            content = body.read(MAX_LAMBDA_ARTIFACT_BYTES + 1)
        finally:
            body.close()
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
        repository=binding.repository, build_run_id=binding.run_id,
        revision_sha256=binding.revision_sha256,
    )


def read_staged_source_artifact(
    s3: Any,
    binding: ArtifactBuildBinding,
    receipt: dict[str, Any],
    staged_object: dict[str, Any],
    *,
    expected_bucket: str,
    expected_bucket_owner: str,
    expected_kms_key_arn: str,
    run_id: str,
    build_arn: str,
) -> LambdaSourceArtifact:
    """Read the exact encrypted copy staged for one Nova plan build."""
    _validate_binding(binding, receipt)
    _refuse_non_lambda(receipt)
    expected_key = f"plans/nova-generated/builds/{build_arn}/source-artifact.zip"
    if (
        not isinstance(staged_object, dict)
        or set(staged_object) != {"bucket", "key", "version_id", "sha256", "size_bytes"}
        or staged_object.get("bucket") != expected_bucket
        or staged_object.get("key") != expected_key
        or staged_object.get("sha256") != binding.artifact_sha256
        or type(staged_object.get("size_bytes")) is not int
        or not 0 < staged_object["size_bytes"] <= MAX_LAMBDA_ARTIFACT_BYTES
        or staged_object.get("size_bytes") != receipt["detail"].get("artifact_size_bytes")
        or not isinstance(expected_bucket_owner, str)
        or not re.fullmatch(r"[0-9]{12}", expected_bucket_owner)
        or not isinstance(expected_kms_key_arn, str)
        or not re.fullmatch(r"arn:aws:kms:[a-z0-9-]+:[0-9]{12}:key/[a-f0-9-]+", expected_kms_key_arn)
        or not isinstance(run_id, str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", run_id)
        or not isinstance(build_arn, str)
        or not re.fullmatch(
            r"arn:aws(?:-us-gov|-cn)?:codebuild:[a-z0-9-]+:[0-9]{12}:build/[A-Za-z0-9_-]+:[A-Za-z0-9-]+",
            build_arn,
        )
        or not isinstance(staged_object.get("version_id"), str)
        or staged_object["version_id"] in {"", "null"}
    ):
        raise ValueError("staged source artifact binding is invalid")
    try:
        response = s3.get_object(
            Bucket=expected_bucket,
            Key=expected_key,
            VersionId=staged_object["version_id"],
            ExpectedBucketOwner=expected_bucket_owner,
        )
        if (
            not isinstance(response, dict)
            or response.get("VersionId") != staged_object["version_id"]
            or response.get("ServerSideEncryption") != "aws:kms"
            or response.get("SSEKMSKeyId") != expected_kms_key_arn
            or response.get("BucketKeyEnabled") is not True
            or response.get("ContentLength") != staged_object["size_bytes"]
        ):
            raise ValueError("staged source artifact version metadata is invalid")
        metadata = response.get("Metadata")
        if (
            not isinstance(metadata, dict)
            or metadata.get("davdeploy-run-id") != run_id
            or metadata.get("davdeploy-source-artifact-sha256") != binding.artifact_sha256
        ):
            raise ValueError("staged source artifact metadata does not match its build")
        body = response.get("Body")
        if body is None:
            raise ValueError("staged source artifact body is unavailable")
        try:
            content = body.read(MAX_LAMBDA_ARTIFACT_BYTES + 1)
        finally:
            body.close()
    except (BotoCoreError, ClientError, OSError, KeyError, TypeError, AttributeError) as error:
        raise ValueError("staged source artifact could not be read safely") from error
    if (
        not isinstance(content, bytes)
        or len(content) != staged_object["size_bytes"]
        or len(content) != response.get("ContentLength")
        or hashlib.sha256(content).hexdigest() != binding.artifact_sha256
        or not zipfile.is_zipfile(io.BytesIO(content))
    ):
        raise ValueError("staged source artifact content failed verification")
    _validate_entrypoint(content)
    return LambdaSourceArtifact(
        revision_id=binding.revision_id,
        source_commit=binding.source_commit,
        sha256=binding.artifact_sha256,
        content=content,
        repository=binding.repository,
        build_run_id=binding.run_id,
        revision_sha256=binding.revision_sha256,
    )


def source_artifact_evidence(
    binding: ArtifactBuildBinding, receipt: dict[str, Any]
) -> dict[str, Any]:
    """Return the non-secret source identity committed into the plan manifest."""
    _validate_binding(binding, receipt)
    _refuse_non_lambda(receipt)
    detail = receipt.get("detail")
    size_bytes = detail.get("artifact_size_bytes") if isinstance(detail, dict) else None
    if type(size_bytes) is not int or not 0 < size_bytes <= MAX_LAMBDA_ARTIFACT_BYTES:
        raise ValueError("source artifact size evidence is invalid")
    return {
        "build_run_id": binding.run_id,
        "repository": binding.repository,
        "source_commit": binding.source_commit,
        "revision_id": binding.revision_id,
        "revision_sha256": binding.revision_sha256,
        "artifact_sha256": binding.artifact_sha256,
        "artifact_size_bytes": size_bytes,
    }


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
    key = _artifact_key(binding, receipt)
    expected = {
        "schema_version": "davdeploy.customer_execution_result.v1", "run_id": binding.run_id,
        "phase": "artifact-build", "status": "SUCCEEDED", "connection_id": binding.connection_id,
        "project_id": binding.project_id, "plan_digest": binding.revision_sha256,
    }
    detail = receipt.get("detail")
    expected_detail = {
        "artifact_s3_uri": f"s3://{binding.bucket}/{key}", "artifact_sha256": binding.artifact_sha256,
        "artifact_version_id": binding.version_id, "source_repository": binding.repository,
        "source_commit": binding.source_commit,
        **({} if is_packaged_receipt(receipt) else {"handler": "index.handler", "runtime": "python3.12"}),
    }
    if (not isinstance(detail, dict) or any(receipt.get(key) != value for key, value in expected.items())
            or any(detail.get(key) != value for key, value in expected_detail.items())):
        raise ValueError("source artifact receipt does not match the durable build")
    if is_container_receipt(receipt):
        image = detail["container_image"]
        if not isinstance(image, dict) or not (
            _CONTAINER_IMAGE_FIELDS <= set(image) <= _CONTAINER_IMAGE_FIELDS | _OPTIONAL_CONTAINER_IMAGE_FIELDS
        ) or ("worker_command" in image and not isinstance(image["worker_command"], list)) or (
            "runtime_capabilities" in image and not isinstance(image["runtime_capabilities"], list)
        ):
            raise ValueError("container image receipt is invalid")
        _image_binding(image)
    if is_static_site_receipt(receipt):
        if is_container_receipt(receipt):
            raise ValueError("source artifact receipt names two artifact kinds")
        StaticSiteBinding.from_receipt(detail["static_site"])


def _valid_artifact_identity(binding: ArtifactBuildBinding) -> bool:
    patterns = (
        (binding.revision_sha256, r"[a-f0-9]{64}"), (binding.artifact_sha256, r"[a-f0-9]{64}"),
        (binding.source_commit, r"[a-f0-9]{40}"), (binding.bucket_owner, r"[0-9]{12}"),
        (binding.bucket, r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]"),
        (binding.repository, r"https://github\.com/[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*"),
    )
    return (all(isinstance(value, str) and re.fullmatch(pattern, value) for value, pattern in patterns)
            and isinstance(binding.version_id, str) and binding.version_id not in {"", "null"})
