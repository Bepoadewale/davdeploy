"""Fetch and restore the exact approved Nova Terraform plan workspace.

This boundary verifies encrypted, version-pinned objects and restores no
customer-controlled archive entries outside the existing strict Terraform
workspace extractor. It does not request AWS credentials or run Terraform.
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from davdeploy.container_image_archive import ContainerImageArchiveError, verify_image_archive
from davdeploy.generated_plan_artifacts import GeneratedPlanArtifactError
from davdeploy.generated_terraform_plan import (
    PINNED_TERRAFORM_VERSION,
    TerraformPlanExecutionError,
    extract_execution_workspace_bundle,
)
from davdeploy.nova_apply_contract import NovaApplyRequest
from davdeploy.nova_static_site_blueprint import SITE_ARCHIVE_FILENAME
from davdeploy.static_site_archive import StaticSiteArchiveError, verify_site_archive
from davdeploy.terraform_provider_pins import trusted_aws_provider_pin


class NovaApplyWorkspaceError(RuntimeError):
    """The exact approved plan/workspace could not be restored safely."""


@dataclass(frozen=True)
class PreparedNovaApplyWorkspace:
    root: Path
    saved_plan_path: Path
    terraform_version: str
    aws_provider_version: str
    provider_lockfile_sha256: str


def prepare_nova_apply_workspace(
    request: NovaApplyRequest,
    *,
    s3_client: Any,
    expected_bucket_owner: str,
    expected_kms_key_arn: str,
    workspace_root: str | Path,
    expected_terraform_version: str = PINNED_TERRAFORM_VERSION,
    expected_aws_provider_version: str | None = None,
    restore_packaged_archives: bool = True,
) -> PreparedNovaApplyWorkspace:
    """Download and verify exact artifact versions into a private directory.

    With no expected provider version, the approved toolchain may name any
    trusted pin, and its lockfile must be exactly that pin's checked-in file.
    """
    if not isinstance(request, NovaApplyRequest):
        raise NovaApplyWorkspaceError("Nova apply request was not validated")
    if request.staged_saved_plan is None or request.staged_execution_workspace is None:
        raise NovaApplyWorkspaceError("Nova apply artifacts are not isolated to the active build")
    if not re.fullmatch(r"\d{12}", expected_bucket_owner):
        raise NovaApplyWorkspaceError("Nova apply artifact owner is invalid")
    if not re.fullmatch(
        r"arn:aws:kms:[a-z0-9-]+:\d{12}:key/[a-f0-9-]+", expected_kms_key_arn
    ):
        raise NovaApplyWorkspaceError("Nova apply artifact encryption key is invalid")
    if (
        request.saved_plan.bucket != request.execution_workspace.bucket
        or request.saved_plan.bucket != request.manifest["artifact"]["bucket"]
    ):
        raise NovaApplyWorkspaceError("Nova apply artifacts do not share the approved bucket")

    root = Path(workspace_root)
    if root.is_symlink() or root.exists():
        raise NovaApplyWorkspaceError("Nova apply workspace path must be new and private")
    try:
        root.mkdir(parents=True, mode=0o700)
        if root.is_symlink() or not root.is_dir() or stat.S_IMODE(root.stat().st_mode) & 0o077:
            raise NovaApplyWorkspaceError("Nova apply workspace directory is not private")
        plan_path = root / "saved.tfplan"
        archive_path = root / "execution-workspace.tar.gz"
        _download_exact_artifact(
            s3_client,
            bucket=request.staged_saved_plan.bucket,
            key=request.staged_saved_plan.key,
            version_id=request.staged_saved_plan.version_id,
            size_bytes=request.staged_saved_plan.size_bytes,
            expected_sha256=request.staged_saved_plan.sha256,
            expected_run_id=request.run_id,
            expected_source_run_id=request.tenant.source_plan_run_id,
            expected_source_version_id=request.saved_plan.version_id,
            expected_bucket_owner=expected_bucket_owner,
            expected_kms_key_arn=expected_kms_key_arn,
            digest_metadata_key="davdeploy-plan-sha256",
            destination=plan_path,
            maximum_bytes=128 * 1024 * 1024,
        )
        _download_exact_artifact(
            s3_client,
            bucket=request.staged_execution_workspace.bucket,
            key=request.staged_execution_workspace.key,
            version_id=request.staged_execution_workspace.version_id,
            size_bytes=request.staged_execution_workspace.size_bytes,
            expected_sha256=request.staged_execution_workspace.sha256,
            expected_run_id=request.run_id,
            expected_source_run_id=request.tenant.source_plan_run_id,
            expected_source_version_id=request.execution_workspace.version_id,
            expected_bucket_owner=expected_bucket_owner,
            expected_kms_key_arn=expected_kms_key_arn,
            digest_metadata_key="davdeploy-workspace-sha256",
            destination=archive_path,
            maximum_bytes=request.execution_workspace.size_bytes,
        )
        terraform_root = extract_execution_workspace_bundle(
            archive_path,
            root / "terraform",
            expected_sha256=request.execution_workspace.sha256,
        )
        _verify_source_artifact_workspace(terraform_root, request.manifest)
        _restore_container_image(s3_client, terraform_root, request.manifest if restore_packaged_archives else {})
        _restore_static_site(s3_client, terraform_root, request.manifest if restore_packaged_archives else {})
        restored_plan = terraform_root / "saved.tfplan"
        if restored_plan.exists() or restored_plan.is_symlink():
            raise NovaApplyWorkspaceError("restored workspace contains an unexpected saved plan")
        # Both paths are created inside the new 0700 worker directory. Moving
        # the already verified 0600 file avoids loading a saved plan (up to
        # 128 MiB) into memory and preserves its restrictive permissions.
        plan_path.replace(restored_plan)
        archive_path.unlink()

        toolchain = request.manifest.get("toolchain")
        if not isinstance(toolchain, dict):
            raise NovaApplyWorkspaceError("approved toolchain binding is unavailable")
        provider_lockfile = terraform_root / ".terraform.lock.hcl"
        lockfile_sha256 = _sha256_file(provider_lockfile)
        provider_version = toolchain.get("aws_provider_version")
        if expected_aws_provider_version is None:
            try:
                trusted_aws_provider_pin(provider_version, lockfile_sha256)
            except ValueError:
                raise NovaApplyWorkspaceError("restored Terraform provider is not a trusted pin") from None
            expected_aws_provider_version = str(provider_version)
        if (
            toolchain.get("terraform_version") != expected_terraform_version
            or provider_version != expected_aws_provider_version
            or toolchain.get("provider_lockfile_sha256") != lockfile_sha256
        ):
            raise NovaApplyWorkspaceError("restored Terraform toolchain does not match approval")
        return PreparedNovaApplyWorkspace(
            root=terraform_root,
            saved_plan_path=restored_plan,
            terraform_version=expected_terraform_version,
            aws_provider_version=expected_aws_provider_version,
            provider_lockfile_sha256=lockfile_sha256,
        )
    except NovaApplyWorkspaceError:
        raise
    except (GeneratedPlanArtifactError, TerraformPlanExecutionError, ContainerImageArchiveError,
            StaticSiteArchiveError, OSError, ValueError):
        raise NovaApplyWorkspaceError("approved Terraform artifacts could not be restored safely") from None


def _restore_container_image(s3_client: Any, root: Path, manifest: dict[str, Any]) -> None:
    """Put the exact approved image archive where the trusted push step reads it."""
    _restore_packaged_archive(s3_client, root / "customer-image.tar", manifest.get("container_image"),
                              verify_image_archive, "container image")


def _restore_static_site(s3_client: Any, root: Path, manifest: dict[str, Any]) -> None:
    """Put the exact approved site archive where the trusted publish step reads it."""
    _restore_packaged_archive(s3_client, root / SITE_ARCHIVE_FILENAME, manifest.get("static_site"),
                              verify_site_archive, "static site")


def _restore_packaged_archive(
    s3_client: Any, destination: Path, approved: object, verify: Any, label: str,
) -> None:
    """Restore DavDeploy's own build output at the version the plan approved.

    The archive's bytes and its content digest are both verified again here.
    """
    if approved is None:
        return
    if not isinstance(approved, dict):
        raise NovaApplyWorkspaceError(f"approved {label} identity is invalid")
    if destination.exists() or destination.is_symlink():
        raise NovaApplyWorkspaceError(f"restored workspace already contains a {label} archive")
    try:
        response = s3_client.get_object(
            Bucket=approved["bucket"], Key=approved["key"], VersionId=approved["version_id"],
            ExpectedBucketOwner=approved["bucket_owner"],
        )
    except (BotoCoreError, ClientError, KeyError, TypeError):
        raise NovaApplyWorkspaceError(f"approved {label} could not be read") from None
    if (response.get("VersionId") != approved["version_id"]
            or response.get("ContentLength") != approved["artifact_size_bytes"]):
        raise NovaApplyWorkspaceError(f"approved {label} version does not match")
    body = response["Body"]
    descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(descriptor, "wb") as target:
        try:
            for chunk in iter(lambda: body.read(1024 * 1024), b""):
                target.write(chunk)
        finally:
            body.close()
    try:
        with destination.open("rb") as archive:
            verified = verify(archive)
        if (
            verified.archive_sha256 != approved["artifact_sha256"]
            or verified.archive_bytes != approved["artifact_size_bytes"]
            or verified.manifest_digest != approved["manifest_digest"]
            or getattr(verified, "index_sha256", approved.get("index_sha256")) != approved.get("index_sha256")
        ):
            raise NovaApplyWorkspaceError(f"{label} archive differs from the approved identity")
    except (NovaApplyWorkspaceError, ContainerImageArchiveError, StaticSiteArchiveError):
        destination.unlink()
        raise


def _verify_source_artifact_workspace(root: Path, manifest: dict[str, Any]) -> None:
    """Confirm that the approved source identity matches the exact workspace ZIP."""
    source_artifact = manifest.get("source_artifact")
    if source_artifact is None:
        return
    artifact_path = root / "customer-lambda.zip"
    try:
        metadata = artifact_path.lstat()
    except OSError:
        raise NovaApplyWorkspaceError("approved Lambda source archive is unavailable") from None
    if not stat.S_ISREG(metadata.st_mode) or artifact_path.is_symlink():
        raise NovaApplyWorkspaceError("approved Lambda source archive is invalid")
    if (
        _sha256_file(artifact_path) != source_artifact.get("artifact_sha256")
        or metadata.st_size != source_artifact.get("artifact_size_bytes")
    ):
        raise NovaApplyWorkspaceError("Lambda source archive differs from the approved identity")


def _download_exact_artifact(
    s3_client: Any,
    *,
    bucket: str,
    key: str,
    version_id: str,
    size_bytes: int,
    expected_sha256: str,
    expected_run_id: str,
    expected_source_run_id: str,
    expected_source_version_id: str,
    expected_bucket_owner: str,
    expected_kms_key_arn: str,
    digest_metadata_key: str,
    destination: Path,
    maximum_bytes: int,
) -> None:
    if (
        not version_id
        or version_id == "null"
        or not re.fullmatch(r"[a-f0-9]{64}", expected_sha256)
        or type(size_bytes) is not int
        or not 0 < size_bytes <= maximum_bytes
        or destination.is_symlink()
        or destination.exists()
    ):
        raise NovaApplyWorkspaceError("approved Terraform artifact reference is invalid")
    try:
        head = s3_client.head_object(
            Bucket=bucket,
            Key=key,
            VersionId=version_id,
            ChecksumMode="ENABLED",
            ExpectedBucketOwner=expected_bucket_owner,
        )
        metadata = head.get("Metadata") if isinstance(head, dict) else None
        if (
            not isinstance(metadata, dict)
            or head.get("VersionId") != version_id
            or head.get("ContentLength") != size_bytes
            or head.get("ServerSideEncryption") != "aws:kms"
            or head.get("SSEKMSKeyId") != expected_kms_key_arn
            or head.get("BucketKeyEnabled") is not True
            or metadata.get(digest_metadata_key) != expected_sha256
            or metadata.get("davdeploy-run-id") != expected_run_id
            or metadata.get("davdeploy-source-run-id") != expected_source_run_id
            or metadata.get("davdeploy-source-version-sha256")
            != hashlib.sha256(expected_source_version_id.encode("utf-8")).hexdigest()
            or head.get("ChecksumSHA256")
            != base64.b64encode(bytes.fromhex(expected_sha256)).decode("ascii")
        ):
            raise NovaApplyWorkspaceError("approved Terraform artifact metadata did not match")
        response = s3_client.get_object(
            Bucket=bucket,
            Key=key,
            VersionId=version_id,
            ChecksumMode="ENABLED",
            ExpectedBucketOwner=expected_bucket_owner,
        )
        body = response.get("Body") if isinstance(response, dict) else None
        response_metadata = response.get("Metadata") if isinstance(response, dict) else None
        if (
            body is None
            or not isinstance(response_metadata, dict)
            or response.get("VersionId") != version_id
            or response.get("ContentLength") != size_bytes
            or response.get("ServerSideEncryption") != "aws:kms"
            or response.get("SSEKMSKeyId") != expected_kms_key_arn
            or response.get("BucketKeyEnabled") is not True
            or response_metadata.get(digest_metadata_key) != expected_sha256
            or response_metadata.get("davdeploy-run-id") != expected_run_id
            or response_metadata.get("davdeploy-source-run-id") != expected_source_run_id
            or response_metadata.get("davdeploy-source-version-sha256")
            != hashlib.sha256(expected_source_version_id.encode("utf-8")).hexdigest()
        ):
            if body is not None:
                body.close()
            raise NovaApplyWorkspaceError("approved Terraform artifact version did not match")
        digest = hashlib.sha256()
        written = 0
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(destination, flags, 0o600)
        try:
            with body, os.fdopen(descriptor, "wb") as output:
                while chunk := body.read(1024 * 1024):
                    if not isinstance(chunk, bytes):
                        raise NovaApplyWorkspaceError("Terraform artifact stream is invalid")
                    written += len(chunk)
                    if written > maximum_bytes or written > size_bytes:
                        raise NovaApplyWorkspaceError("Terraform artifact exceeds its size limit")
                    digest.update(chunk)
                    output.write(chunk)
        except BaseException:
            destination.unlink(missing_ok=True)
            raise
        if written != size_bytes or digest.hexdigest() != expected_sha256:
            destination.unlink(missing_ok=True)
            raise NovaApplyWorkspaceError("Terraform artifact failed its exact digest check")
    except NovaApplyWorkspaceError:
        raise
    except (BotoCoreError, ClientError, OSError, TypeError, ValueError):
        raise NovaApplyWorkspaceError("approved Terraform artifact could not be read safely") from None


def _sha256_file(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise NovaApplyWorkspaceError("provider lockfile is unavailable")
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
