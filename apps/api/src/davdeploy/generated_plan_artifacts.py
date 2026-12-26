"""Encrypted, version-pinned storage for generated Terraform saved plans."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import stat
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from davdeploy.container_image_archive import MAX_IMAGE_ARCHIVE_BYTES
from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
from davdeploy.generated_plan_ownership import (
    UNTAGGABLE_RESOURCE_TYPES_WITH_STATE_OWNERSHIP,
    UntaggedResourceOwnershipRecord,
)
from davdeploy.generated_plan_policy import GeneratedPlanPolicyResult
from davdeploy.generated_plan_pricing import (
    pricing_evidence_document_is_valid,
    pricing_evidence_is_fresh,
    pricing_evidence_safe_summary,
)
from davdeploy.generated_plan_static_site_policy import publishes_static_site
from davdeploy.generated_provider_validation import (
    GeneratedProviderSchemaError,
    validate_provider_schema_format_version,
)
from davdeploy.generated_terraform_plan import (
    MAX_EXECUTION_WORKSPACE_BYTES,
    GeneratedTerraformPlan,
)
from davdeploy.nova_apply_access import (
    MAX_SESSION_POLICY_BYTES,
    NOVA_APPLY_ACCESS_POLICY_VERSION,
)
from davdeploy.nova_container_image_push import container_image_digest
from davdeploy.nova_static_site_blueprint import static_site_digest
from davdeploy.static_site_archive import MAX_SITE_ARCHIVE_BYTES

MAX_SAVED_PLAN_BYTES = 128 * 1024 * 1024
NOVA_PLAN_OBJECT_PREFIX = "plans/nova-generated"
UNAVAILABLE_PRICING_REASON = "regional_pricing_evaluator_not_integrated"


class GeneratedPlanArtifactError(RuntimeError):
    """Plan artifact storage failed without exposing provider or customer data."""


@dataclass(frozen=True)
class StoredPlanObject:
    bucket: str
    key: str
    version_id: str
    size_bytes: int
    sha256: str


class S3GeneratedPlanArtifactStore:
    """Write one exact plan version and verify its bytes through S3 before use."""

    def __init__(
        self,
        *,
        bucket: str,
        kms_key_arn: str,
        expected_bucket_owner: str,
        client: Any | None = None,
        max_bytes: int = MAX_SAVED_PLAN_BYTES,
    ) -> None:
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket):
            raise ValueError("generated-plan bucket name is invalid")
        if not re.fullmatch(r"arn:aws:kms:[a-z0-9-]+:\d{12}:key/[a-f0-9-]+", kms_key_arn):
            raise ValueError("generated-plan KMS key must be a concrete key ARN")
        if not re.fullmatch(r"\d{12}", expected_bucket_owner):
            raise ValueError("expected S3 bucket owner is invalid")
        if max_bytes < 1 or max_bytes > MAX_SAVED_PLAN_BYTES:
            raise ValueError("generated-plan size limit is invalid")
        self.bucket = bucket
        self.kms_key_arn = kms_key_arn
        self.expected_bucket_owner = expected_bucket_owner
        self.client = client or boto3.client("s3")
        self.max_bytes = max_bytes

    def store_saved_plan(
        self,
        path: str | Path,
        *,
        organization_id: str,
        project_id: str,
        revision_id: str,
        run_id: str,
        expected_sha256: str,
    ) -> StoredPlanObject:
        plan_path = Path(path)
        self._validate_plan_file(plan_path, expected_sha256)
        try:
            parsed_run_id = uuid.UUID(run_id)
        except (AttributeError, ValueError):
            parsed_run_id = None
        if parsed_run_id is None or str(parsed_run_id) != run_id.lower():
            raise GeneratedPlanArtifactError("generated-plan run identifier is invalid")
        run_id = str(parsed_run_id)

        size = plan_path.stat().st_size
        key = self._key(organization_id, project_id, revision_id, run_id, expected_sha256)
        checksum = base64.b64encode(bytes.fromhex(expected_sha256)).decode("ascii")
        try:
            with plan_path.open("rb") as body:
                response = self.client.put_object(
                    Bucket=self.bucket,
                    Key=key,
                    Body=body,
                    ContentLength=size,
                    ContentType="application/vnd.hashicorp.terraform.plan",
                    ServerSideEncryption="aws:kms",
                    SSEKMSKeyId=self.kms_key_arn,
                    ChecksumSHA256=checksum,
                    IfNoneMatch="*",
                    ExpectedBucketOwner=self.expected_bucket_owner,
                    Metadata={
                        "davdeploy-plan-sha256": expected_sha256,
                        "davdeploy-run-id": run_id,
                    },
                )
            version_id = response.get("VersionId")
            if not isinstance(version_id, str) or not version_id or version_id == "null":
                raise GeneratedPlanArtifactError("generated-plan bucket versioning is unavailable")
            stored = StoredPlanObject(self.bucket, key, version_id, size, expected_sha256)
            self.verify_stored_plan(
                stored,
                run_id=run_id,
                organization_id=organization_id,
                project_id=project_id,
                revision_id=revision_id,
            )
        except GeneratedPlanArtifactError:
            raise
        except (BotoCoreError, ClientError, OSError, ValueError, TypeError):
            raise GeneratedPlanArtifactError(
                "generated plan could not be securely stored and verified"
            ) from None

        return StoredPlanObject(self.bucket, key, version_id, size, expected_sha256)

    def store_execution_workspace(
        self,
        path: str | Path,
        *,
        organization_id: str,
        project_id: str,
        revision_id: str,
        run_id: str,
        expected_sha256: str,
    ) -> StoredPlanObject:
        """Persist the exact initialized workspace required by a future apply."""
        workspace_path = Path(path)
        self._validate_artifact_file(
            workspace_path,
            expected_sha256,
            max_bytes=MAX_EXECUTION_WORKSPACE_BYTES,
        )
        try:
            parsed_run_id = uuid.UUID(run_id)
        except (AttributeError, ValueError):
            parsed_run_id = None
        if parsed_run_id is None or str(parsed_run_id) != run_id.lower():
            raise GeneratedPlanArtifactError("generated-plan run identifier is invalid")
        run_id = str(parsed_run_id)

        size = workspace_path.stat().st_size
        key = self._key(
            organization_id,
            project_id,
            revision_id,
            run_id,
            expected_sha256,
            artifact_kind="workspace",
        )
        checksum = base64.b64encode(bytes.fromhex(expected_sha256)).decode("ascii")
        try:
            with workspace_path.open("rb") as body:
                response = self.client.put_object(
                    Bucket=self.bucket,
                    Key=key,
                    Body=body,
                    ContentLength=size,
                    ContentType="application/vnd.davdeploy.terraform-workspace+gzip",
                    ServerSideEncryption="aws:kms",
                    SSEKMSKeyId=self.kms_key_arn,
                    ChecksumSHA256=checksum,
                    IfNoneMatch="*",
                    ExpectedBucketOwner=self.expected_bucket_owner,
                    Metadata={
                        "davdeploy-workspace-sha256": expected_sha256,
                        "davdeploy-run-id": run_id,
                    },
                )
            version_id = response.get("VersionId")
            if not isinstance(version_id, str) or not version_id or version_id == "null":
                raise GeneratedPlanArtifactError("generated-plan bucket versioning is unavailable")
            stored = StoredPlanObject(self.bucket, key, version_id, size, expected_sha256)
            self.verify_execution_workspace(
                stored,
                run_id=run_id,
                organization_id=organization_id,
                project_id=project_id,
                revision_id=revision_id,
            )
        except GeneratedPlanArtifactError:
            raise
        except (BotoCoreError, ClientError, OSError, ValueError, TypeError):
            raise GeneratedPlanArtifactError(
                "Terraform execution workspace could not be securely persisted"
            ) from None
        return StoredPlanObject(self.bucket, key, version_id, size, expected_sha256)

    def verify_stored_plan(
        self,
        stored: StoredPlanObject,
        *,
        run_id: str,
        organization_id: str,
        project_id: str,
        revision_id: str,
        build_arn: str | None = None,
    ) -> None:
        """Verify the exact S3 object version before exposing or approving its manifest."""
        self._verify_stored_file(
            stored,
            run_id=run_id,
            organization_id=organization_id,
            project_id=project_id,
            revision_id=revision_id,
            build_arn=build_arn,
            artifact_kind="plan",
            digest_metadata_key="davdeploy-plan-sha256",
            max_bytes=self.max_bytes,
        )

    def verify_execution_workspace(
        self,
        stored: StoredPlanObject,
        *,
        run_id: str,
        organization_id: str,
        project_id: str,
        revision_id: str,
        build_arn: str | None = None,
    ) -> None:
        """Verify the exact encrypted workspace archive used for Terraform planning."""
        self._verify_stored_file(
            stored,
            run_id=run_id,
            organization_id=organization_id,
            project_id=project_id,
            revision_id=revision_id,
            build_arn=build_arn,
            artifact_kind="workspace",
            digest_metadata_key="davdeploy-workspace-sha256",
            max_bytes=MAX_EXECUTION_WORKSPACE_BYTES,
        )

    def _verify_stored_file(
        self,
        stored: StoredPlanObject,
        *,
        run_id: str,
        organization_id: str,
        project_id: str,
        revision_id: str,
        build_arn: str | None,
        artifact_kind: str,
        digest_metadata_key: str,
        max_bytes: int,
    ) -> None:
        if build_arn is None:
            build_arn = self._build_arn_from_key(stored.key)
        expected_key = self._key(
            organization_id,
            project_id,
            revision_id,
            run_id,
            stored.sha256,
            build_arn=build_arn,
            artifact_kind=artifact_kind,
        )
        if (
            stored.bucket != self.bucket
            or stored.key != expected_key
            or not stored.version_id
            or stored.version_id == "null"
            or not re.fullmatch(r"[a-f0-9]{64}", stored.sha256)
            or stored.size_bytes <= 0
            or stored.size_bytes > max_bytes
        ):
            raise GeneratedPlanArtifactError("generated-plan artifact reference is invalid")
        try:
            head = self.client.head_object(
                Bucket=stored.bucket,
                Key=stored.key,
                VersionId=stored.version_id,
                ChecksumMode="ENABLED",
                ExpectedBucketOwner=self.expected_bucket_owner,
            )
            self._verify_head(
                head,
                stored.size_bytes,
                stored.sha256,
                run_id,
                digest_metadata_key=digest_metadata_key,
            )
            digest = hashlib.sha256()
            size = 0
            response = self.client.get_object(
                Bucket=stored.bucket,
                Key=stored.key,
                VersionId=stored.version_id,
                ExpectedBucketOwner=self.expected_bucket_owner,
            )
            stream = response.get("Body")
            if stream is None:
                raise GeneratedPlanArtifactError("stored generated plan could not be read back")
            try:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    size += len(chunk)
                    if size > max_bytes:
                        raise GeneratedPlanArtifactError(
                            "stored generated plan exceeds its size limit"
                        )
                    digest.update(chunk)
            finally:
                stream.close()
            if size != stored.size_bytes or digest.hexdigest() != stored.sha256:
                raise GeneratedPlanArtifactError(
                    "stored generated plan failed integrity verification"
                )
        except GeneratedPlanArtifactError:
            raise
        except (BotoCoreError, ClientError, OSError, ValueError, TypeError):
            raise GeneratedPlanArtifactError(
                "stored generated plan could not be verified"
            ) from None

    @staticmethod
    def _build_arn_from_key(key: str) -> str | None:
        prefix = f"{NOVA_PLAN_OBJECT_PREFIX}/builds/"
        if not isinstance(key, str) or not key.startswith(prefix):
            return None
        remainder = key[len(prefix) :]
        marker = remainder.find("/org-")
        if marker <= 0:
            raise GeneratedPlanArtifactError("generated-plan build artifact key is invalid")
        build_arn = remainder[:marker]
        if not re.fullmatch(
            r"arn:aws(?:-us-gov|-cn)?:codebuild:[a-z0-9-]+:\d{12}:build/[A-Za-z0-9_-]+:[A-Za-z0-9-]+",
            build_arn,
        ):
            raise GeneratedPlanArtifactError("generated-plan build artifact key is invalid")
        return build_arn

    def _verify_head(
        self,
        head: dict[str, Any],
        size: int,
        digest: str,
        run_id: str,
        *,
        digest_metadata_key: str,
    ) -> None:
        if (
            head.get("ContentLength") != size
            or head.get("ServerSideEncryption") != "aws:kms"
            or head.get("SSEKMSKeyId") != self.kms_key_arn
            or head.get("Metadata", {}).get(digest_metadata_key) != digest
            or head.get("Metadata", {}).get("davdeploy-run-id") != run_id
        ):
            raise GeneratedPlanArtifactError("stored generated plan metadata failed verification")

    def _validate_plan_file(self, path: Path, expected_sha256: str) -> None:
        self._validate_artifact_file(path, expected_sha256, max_bytes=self.max_bytes)

    @staticmethod
    def _validate_artifact_file(
        path: Path, expected_sha256: str, *, max_bytes: int
    ) -> None:
        if not re.fullmatch(r"[a-f0-9]{64}", expected_sha256):
            raise GeneratedPlanArtifactError("generated-plan digest is invalid")
        if path.is_symlink() or not path.is_file():
            raise GeneratedPlanArtifactError("generated saved plan is unavailable")
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode & 0o077:
            raise GeneratedPlanArtifactError("generated saved plan permissions are not private")
        size = path.stat().st_size
        if size <= 0 or size > max_bytes:
            raise GeneratedPlanArtifactError("generated artifact is outside the allowed size limit")
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != expected_sha256:
            raise GeneratedPlanArtifactError("generated saved plan digest does not match")

    @staticmethod
    def _key(
        organization_id: str,
        project_id: str,
        revision_id: str,
        run_id: str,
        digest: str,
        *,
        build_arn: str | None = None,
        artifact_kind: str = "plan",
    ) -> str:
        identifiers = (organization_id, project_id, revision_id)
        if any(
            not isinstance(value, str) or not value or len(value) > 160 for value in identifiers
        ):
            raise GeneratedPlanArtifactError("generated-plan tenant scope is invalid")
        scope = [hashlib.sha256(value.encode("utf-8")).hexdigest()[:32] for value in identifiers]
        if artifact_kind not in {"plan", "workspace"}:
            raise GeneratedPlanArtifactError("generated-plan artifact type is invalid")
        suffix = ".tfplan" if artifact_kind == "plan" else ".workspace.tar.gz"
        if build_arn is not None:
            if not re.fullmatch(
                r"arn:aws(?:-us-gov|-cn)?:codebuild:[a-z0-9-]+:\d{12}:build/[A-Za-z0-9_-]+:[A-Za-z0-9-]+",
                build_arn,
            ):
                raise GeneratedPlanArtifactError("generated-plan CodeBuild ARN is invalid")
            return (
                f"{NOVA_PLAN_OBJECT_PREFIX}/builds/{build_arn}/"
                f"org-{scope[0]}/project-{scope[1]}/revision-{scope[2]}/{digest}{suffix}"
            )
        return f"{NOVA_PLAN_OBJECT_PREFIX}/org-{scope[0]}/project-{scope[1]}/revision-{scope[2]}/{run_id}/{digest}{suffix}"


def configured_generated_plan_artifact_store() -> S3GeneratedPlanArtifactStore | None:
    enabled = os.getenv("DAVDEPLOY_NOVA_PLAN_REVIEWS_ENABLED", "false").lower() == "true"
    if not enabled:
        return None
    bucket = os.getenv("DAVDEPLOY_NOVA_PLAN_ARTIFACT_BUCKET", "").strip()
    kms_key_arn = os.getenv("DAVDEPLOY_NOVA_PLAN_KMS_KEY_ARN", "").strip()
    owner = os.getenv("DAVDEPLOY_NOVA_PLAN_BUCKET_OWNER", "").strip()
    if not bucket or not kms_key_arn or not owner:
        raise GeneratedPlanArtifactError("generated-plan artifact storage is not fully configured")
    try:
        return S3GeneratedPlanArtifactStore(
            bucket=bucket,
            kms_key_arn=kms_key_arn,
            expected_bucket_owner=owner,
        )
    except ValueError:
        raise GeneratedPlanArtifactError(
            "generated-plan artifact storage configuration is invalid"
        ) from None


def canonical_json_digest(document: dict[str, Any]) -> str:
    encoded = json.dumps(
        document,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _source_artifact_identity_is_valid(document: dict[str, Any]) -> bool:
    return all((
        isinstance(document.get("build_run_id"), str)
        and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", document["build_run_id"]),
        isinstance(document.get("repository"), str)
        and re.fullmatch(
            r"https://github\.com/[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*",
            document["repository"],
        ),
        isinstance(document.get("source_commit"), str)
        and re.fullmatch(r"[a-f0-9]{40}", document["source_commit"]),
    ))


def source_artifact_code_hash(document: object, revision_id: str, revision_sha256: str) -> str:
    """Validate immutable source provenance and return its Lambda-compatible digest."""
    if not isinstance(document, dict) or set(document) != {
        "build_run_id", "repository", "source_commit", "revision_id",
        "revision_sha256", "artifact_sha256", "artifact_size_bytes",
    }:
        raise GeneratedPlanArtifactError("Lambda source provenance is malformed")
    artifact_sha256 = document.get("artifact_sha256")
    if not isinstance(artifact_sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", artifact_sha256):
        raise GeneratedPlanArtifactError("Lambda source provenance is malformed")
    if (
        not isinstance(revision_sha256, str)
        or not re.fullmatch(r"[a-f0-9]{64}", revision_sha256)
    ):
        raise GeneratedPlanArtifactError("Lambda source revision digest is malformed")
    if (
        document.get("revision_id") != revision_id
        or document.get("revision_sha256") != revision_sha256
    ):
        raise GeneratedPlanArtifactError("Lambda source provenance does not match its revision")
    if not _source_artifact_identity_is_valid(document):
        raise GeneratedPlanArtifactError("Lambda source provenance is malformed")
    size_bytes = document.get("artifact_size_bytes")
    if type(size_bytes) is not int or not 0 < size_bytes <= 50 * 1024 * 1024:
        raise GeneratedPlanArtifactError("Lambda source provenance is malformed")
    return base64.b64encode(bytes.fromhex(artifact_sha256)).decode("ascii")


def generated_plan_manifest_version(
    *, has_source_artifact: bool, has_untagged_resources: bool, has_remote_state: bool,
    has_pricing: bool, has_container_image: bool = False, has_static_site: bool = False,
) -> int:
    if has_static_site:
        return 25
    if has_container_image:
        return 24
    if has_source_artifact:
        return 23
    if has_pricing:
        if has_untagged_resources:
            return 22
        return 21 if has_remote_state else 20
    if has_untagged_resources:
        return 19
    return 18 if has_remote_state else 17


CONTAINER_IMAGE_EVIDENCE_FIELDS = frozenset({
    "build_run_id", "repository", "source_commit", "revision_id", "revision_sha256", "bucket",
    "bucket_owner", "key", "version_id", "artifact_sha256", "artifact_size_bytes", "manifest_digest",
})


def validate_container_image_evidence(
    document: object, revision_id: str, revision_sha256: object, manifest_digest: object,
) -> dict[str, Any]:
    """The approved image archive identity, bound to its revision and the plan's digest."""
    if not isinstance(document, dict) or set(document) != CONTAINER_IMAGE_EVIDENCE_FIELDS:
        raise GeneratedPlanArtifactError("container image provenance is malformed")
    size = document.get("artifact_size_bytes")
    key = document.get("key")
    if (
        document.get("revision_id") != revision_id
        or document.get("revision_sha256") != revision_sha256
        or document.get("manifest_digest") != manifest_digest
        or not isinstance(document.get("artifact_sha256"), str)
        or not re.fullmatch(r"[a-f0-9]{64}", document["artifact_sha256"])
        or not isinstance(document.get("source_commit"), str)
        or not re.fullmatch(r"[a-f0-9]{40}", document["source_commit"])
        or not isinstance(document.get("bucket_owner"), str)
        or not re.fullmatch(r"[0-9]{12}", document["bucket_owner"])
        or not isinstance(document.get("version_id"), str)
        or document["version_id"] in {"", "null"}
        or type(size) is not int
        or not 0 < size <= MAX_IMAGE_ARCHIVE_BYTES
        or not isinstance(key, str)
        or not re.fullmatch(
            r"davdeploy/customer/[A-Za-z0-9_-]{1,80}/projects/[A-Za-z0-9_-]{1,80}/artifacts/"
            + re.escape(str(revision_sha256))
            + "/" + re.escape(str(document.get("build_run_id"))) + "/image.tar",
            key,
        )
    ):
        raise GeneratedPlanArtifactError("container image provenance is malformed")
    return document


STATIC_SITE_EVIDENCE_FIELDS = CONTAINER_IMAGE_EVIDENCE_FIELDS | {"index_sha256"}


def validate_static_site_evidence(
    document: object, revision_id: str, revision_sha256: object, manifest_digest: object,
) -> dict[str, Any]:
    """The approved site archive identity, bound to its revision and the plan's digest."""
    if not isinstance(document, dict) or set(document) != STATIC_SITE_EVIDENCE_FIELDS:
        raise GeneratedPlanArtifactError("static site provenance is malformed")
    size = document.get("artifact_size_bytes")
    key = document.get("key")
    if (
        document.get("revision_id") != revision_id
        or document.get("revision_sha256") != revision_sha256
        or document.get("manifest_digest") != manifest_digest
        or not isinstance(manifest_digest, str)
        or not re.fullmatch(r"sha256:[a-f0-9]{64}", manifest_digest)
        or not all(
            isinstance(document.get(name), str) and re.fullmatch(r"[a-f0-9]{64}", document[name])
            for name in ("artifact_sha256", "index_sha256")
        )
        or not isinstance(document.get("source_commit"), str)
        or not re.fullmatch(r"[a-f0-9]{40}", document["source_commit"])
        or not isinstance(document.get("bucket_owner"), str)
        or not re.fullmatch(r"[0-9]{12}", document["bucket_owner"])
        or not isinstance(document.get("version_id"), str)
        or document["version_id"] in {"", "null"}
        or type(size) is not int
        or not 0 < size <= MAX_SITE_ARCHIVE_BYTES
        or not isinstance(key, str)
        or not re.fullmatch(
            r"davdeploy/customer/[A-Za-z0-9_-]{1,80}/projects/[A-Za-z0-9_-]{1,80}/artifacts/"
            + re.escape(str(revision_sha256))
            + "/" + re.escape(str(document.get("build_run_id"))) + "/site.tar",
            key,
        )
    ):
        raise GeneratedPlanArtifactError("static site provenance is malformed")
    return document


def _validated_static_site_for_proposal(
    proposal: GeneratedDeploymentProposal,
    plan: GeneratedTerraformPlan,
    revision_id: str,
    revision_sha256: str,
) -> dict[str, Any] | None:
    digest = static_site_digest(proposal) if publishes_static_site(proposal) else None
    if (digest is None) != (plan.static_site is None):
        raise GeneratedPlanArtifactError("static site provenance is incomplete")
    if digest is None:
        return None
    return validate_static_site_evidence(plan.static_site, revision_id, revision_sha256, digest)


def _validated_container_image_for_proposal(
    proposal: GeneratedDeploymentProposal,
    plan: GeneratedTerraformPlan,
    revision_id: str,
    revision_sha256: str,
) -> dict[str, Any] | None:
    digest = container_image_digest(proposal)
    if (digest is None) != (plan.container_image is None):
        raise GeneratedPlanArtifactError("container image provenance is incomplete")
    if digest is None:
        return None
    return validate_container_image_evidence(plan.container_image, revision_id, revision_sha256, digest)


def _validated_source_artifact_for_proposal(
    proposal: GeneratedDeploymentProposal,
    plan: GeneratedTerraformPlan,
    revision_id: str,
    revision_sha256: str,
) -> dict[str, Any] | None:
    lambda_resources = [
        resource for resource in proposal.resources if resource.resource_type == "aws_lambda_function"
    ]
    source_artifact = plan.source_artifact
    if bool(lambda_resources) != isinstance(source_artifact, dict):
        raise GeneratedPlanArtifactError("Lambda source provenance is incomplete")
    if source_artifact is not None:
        expected_source_code_hash = source_artifact_code_hash(
            source_artifact, revision_id, revision_sha256
        )
        if any(
            resource.arguments.get("filename") != "customer-lambda.zip"
            or resource.arguments.get("source_code_hash") != expected_source_code_hash
            for resource in lambda_resources
        ):
            raise GeneratedPlanArtifactError("Lambda source provenance does not match the proposal")
    return source_artifact


def policy_evidence(policy: GeneratedPlanPolicyResult) -> tuple[dict[str, Any], str]:
    findings = [
        {
            "code": item.code,
            "severity": item.severity,
            "address": item.address,
            "message": item.message,
        }
        for item in policy.findings
    ]
    evidence = {
        "version": policy.policy_version,
        "verdict": policy.verdict.value,
        "human_approval_required": policy.human_approval_required,
        "findings": findings,
    }
    return evidence, canonical_json_digest(evidence)


def apply_access_is_ready(apply_access: object) -> bool:
    """True when a manifest carries a current, self-consistent apply session policy."""
    if not isinstance(apply_access, dict) or apply_access.get("status") != "READY":
        return False
    document = apply_access.get("session_policy")
    if not isinstance(document, dict) or apply_access.get("version") != NOVA_APPLY_ACCESS_POLICY_VERSION:
        return False
    encoded = json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
    return (
        len(encoded) <= MAX_SESSION_POLICY_BYTES
        and hashlib.sha256(encoded).hexdigest() == apply_access.get("session_policy_sha256")
    )


def planning_boundary(*, remote_state_isolated: bool, apply_access: object = None) -> dict[str, Any]:
    """A plan may be approved and applied only with tenant-isolated state and
    apply credentials scoped to it (ADR-015)."""
    allowed = remote_state_isolated and apply_access_is_ready(apply_access)
    return {
        "mode": "TENANT_ISOLATED_HTTP_STATE" if remote_state_isolated else "INITIAL_PLAN_NO_REMOTE_STATE",
        "approval_allowed": allowed,
        "execution_allowed": allowed,
    }


def generated_plan_manifest(
    *,
    organization_id: str,
    project_id: str,
    revision_id: str,
    revision_sha256: str,
    stored_object: StoredPlanObject,
    workspace_object: StoredPlanObject,
    plan: GeneratedTerraformPlan,
    proposal: GeneratedDeploymentProposal,
    policy_digest: str,
    created_at: str,
    remote_state: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Build canonical, secret-free review material for exact plan bytes."""
    if remote_state is not None:
        try:
            state_id = remote_state.get("state_id")
            canonical_state_id = str(uuid.UUID(state_id))
        except (AttributeError, TypeError, ValueError):
            raise GeneratedPlanArtifactError("remote Terraform state evidence is malformed") from None
        if (
            set(remote_state) != {"state_id", "scope_sha256"}
            or state_id != canonical_state_id
            or not re.fullmatch(r"[a-f0-9]{64}", remote_state.get("scope_sha256", ""))
        ):
            raise GeneratedPlanArtifactError("remote Terraform state evidence is malformed")
    if (
        not isinstance(plan.plan_access_policy_version, str)
        or not plan.plan_access_policy_version
        or not isinstance(plan.plan_access_policy_sha256, str)
        or not re.fullmatch(r"[a-f0-9]{64}", plan.plan_access_policy_sha256)
    ):
        raise GeneratedPlanArtifactError("customer plan permission evidence is malformed")
    try:
        provider_schema_format_version = validate_provider_schema_format_version(
            plan.provider_schema_format_version
        )
    except GeneratedProviderSchemaError:
        raise GeneratedPlanArtifactError("provider schema format evidence is malformed") from None
    if not re.fullmatch(r"[a-f0-9]{64}", plan.provider_schema_sha256):
        raise GeneratedPlanArtifactError("provider schema digest evidence is malformed")
    if (
        not isinstance(workspace_object, StoredPlanObject)
        or not workspace_object.version_id
        or workspace_object.version_id == "null"
        or workspace_object.size_bytes <= 0
        or workspace_object.size_bytes > MAX_EXECUTION_WORKSPACE_BYTES
        or not re.fullmatch(r"[a-f0-9]{64}", workspace_object.sha256)
        or workspace_object.sha256 != plan.workspace_bundle_sha256
        or not isinstance(plan.workspace_bundle_path, str)
        or not plan.workspace_bundle_path
    ):
        raise GeneratedPlanArtifactError("execution workspace evidence is malformed")
    if (
        not isinstance(proposal, GeneratedDeploymentProposal)
        or proposal.requirements.region != plan.region
        or canonical_json_digest(proposal.model_dump(mode="json")) != plan.proposal_sha256
    ):
        raise GeneratedPlanArtifactError(
            "proposal verification evidence does not match the saved plan digest"
        )
    source_artifact = _validated_source_artifact_for_proposal(
        proposal, plan, revision_id, revision_sha256
    )
    container_image = _validated_container_image_for_proposal(
        proposal, plan, revision_id, revision_sha256
    )
    static_site = _validated_static_site_for_proposal(proposal, plan, revision_id, revision_sha256)
    untagged_resources = plan.untagged_resource_ownership
    if untagged_resources and remote_state is None:
        raise GeneratedPlanArtifactError(
            "untaggable resource ownership requires tenant-scoped remote state"
        )
    if not isinstance(untagged_resources, tuple) or len(untagged_resources) > 2_000 or any(
        not isinstance(item, UntaggedResourceOwnershipRecord)
        or item.resource_type not in UNTAGGABLE_RESOURCE_TYPES_WITH_STATE_OWNERSHIP
        or not item.address.startswith(item.resource_type + ".")
        for item in untagged_resources
    ):
        raise GeneratedPlanArtifactError("untaggable resource ownership evidence is malformed")
    if len({item.address for item in untagged_resources}) != len(untagged_resources):
        raise GeneratedPlanArtifactError("untaggable resource ownership evidence is malformed")
    pricing_document = (
        plan.pricing.as_manifest_document() if plan.pricing is not None else None
    )
    pricing_summary = pricing_evidence_safe_summary(pricing_document)
    manifest = {
        "manifest_version": generated_plan_manifest_version(
            has_source_artifact=source_artifact is not None,
            has_untagged_resources=bool(untagged_resources),
            has_remote_state=remote_state is not None,
            has_pricing=pricing_document is not None,
            has_container_image=container_image is not None,
            has_static_site=static_site is not None,
        ),
        "tenant": {
            "organization_id": organization_id,
            "project_id": project_id,
            "revision_id": revision_id,
        },
        "target": {"account_id": plan.target_account_id, "region": plan.region},
        "toolchain": {
            "terraform_version": plan.terraform_version,
            "aws_provider_version": plan.aws_provider_version,
            "provider_lockfile_sha256": plan.provider_lockfile_sha256,
            "provider_schema_format_version": provider_schema_format_version,
            "provider_schema_sha256": plan.provider_schema_sha256,
        },
        "digests": {
            "customer_revision_sha256": revision_sha256,
            "proposal_sha256": plan.proposal_sha256,
            "trusted_context_sha256": plan.context_sha256,
            "configuration_sha256": plan.configuration_sha256,
            "ownership_scope_sha256": plan.ownership_scope_sha256,
            "ownership_plan_id_sha256": plan.ownership_plan_id_sha256,
            "saved_plan_sha256": stored_object.sha256,
            "workspace_sha256": workspace_object.sha256,
            "policy_sha256": policy_digest,
        },
        "policy": {
            "version": plan.policy.policy_version,
            "verdict": plan.policy.verdict.value,
            "human_approval_required": plan.policy.human_approval_required,
        },
        "customer_plan_access": {
            "version": plan.plan_access_policy_version,
            "session_policy_sha256": plan.plan_access_policy_sha256,
        },
        "customer_apply_access": {
            "status": "UNAVAILABLE",
            "version": "UNAVAILABLE",
            "session_policy_sha256": "0" * 64,
            "session_policy": None,
        },
        "proposal_requirements": {
            "status": "PROPOSED_UNVALIDATED_NOT_EXECUTED",
            "health_assertions": [
                item.model_dump(mode="json") for item in proposal.health_assertions
            ],
            "recovery": proposal.recovery.model_dump(mode="json"),
            "cost_assumptions": [
                item.model_dump(mode="json") for item in proposal.cost_assumptions
            ],
            "assumptions": list(proposal.assumptions),
            "limitations": list(proposal.limitations),
        },
        **({"source_artifact": source_artifact} if source_artifact is not None else {}),
        **({"container_image": container_image} if container_image is not None else {}),
        **({"static_site": static_site} if static_site is not None else {}),
        "summary": {
            "create_count": plan.summary.create_count,
            "update_count": plan.summary.update_count,
            "delete_count": plan.summary.delete_count,
            "replacement_count": plan.summary.replacement_count,
            "read_count": plan.summary.read_count,
            "no_op_count": plan.summary.no_op_count,
            "drift_count": plan.summary.drift_count,
            "contains_sensitive_changes": plan.summary.contains_sensitive_changes,
        },
        "planning_boundary": planning_boundary(remote_state_isolated=remote_state is not None),
        "pricing": {
            "status": "UNAVAILABLE",
            "region": plan.region,
            "currency": None,
            "monthly_cost": None,
            "evidence_sha256": None,
            "reason_code": UNAVAILABLE_PRICING_REASON,
        },
        "artifact": {
            "bucket": stored_object.bucket,
            "key": stored_object.key,
            "version_id": stored_object.version_id,
            "size_bytes": stored_object.size_bytes,
        },
        "execution_workspace": {
            "bucket": workspace_object.bucket,
            "key": workspace_object.key,
            "version_id": workspace_object.version_id,
            "size_bytes": workspace_object.size_bytes,
            "sha256": workspace_object.sha256,
        },
        "created_at": created_at,
    }
    if pricing_document is not None:
        manifest["digests"].update(
            {
                "pricing_evidence_sha256": plan.pricing.evidence_sha256,
                "pricing_context_sha256": plan.pricing.pricing_context_sha256,
                "plan_json_sha256": plan.pricing.plan_json_sha256,
            }
        )
        manifest["summary"]["pricing"] = pricing_summary
        manifest["pricing"] = pricing_summary
        manifest["pricing_evidence"] = pricing_document
    apply_policy_document = getattr(plan, "apply_access_policy_document", None)
    apply_policy_version = getattr(plan, "apply_access_policy_version", "UNAVAILABLE")
    apply_policy_sha256 = getattr(plan, "apply_access_policy_sha256", "0" * 64)
    if (
        isinstance(apply_policy_document, dict)
        and apply_policy_version == NOVA_APPLY_ACCESS_POLICY_VERSION
        and isinstance(apply_policy_sha256, str)
        and re.fullmatch(r"[a-f0-9]{64}", apply_policy_sha256)
    ):
        encoded_apply_policy = json.dumps(
            apply_policy_document, sort_keys=True, separators=(",", ":")
        ).encode()
        if (
            len(encoded_apply_policy) <= MAX_SESSION_POLICY_BYTES
            and hashlib.sha256(encoded_apply_policy).hexdigest() == apply_policy_sha256
            and apply_policy_document.get("Version") == "2012-10-17"
            and isinstance(apply_policy_document.get("Statement"), list)
        ):
            manifest["customer_apply_access"] = {
                "status": "READY",
                "version": apply_policy_version,
                "session_policy_sha256": apply_policy_sha256,
                "session_policy": apply_policy_document,
            }
    if remote_state is not None:
        manifest["remote_state"] = remote_state
    manifest["planning_boundary"] = planning_boundary(
        remote_state_isolated=remote_state is not None,
        apply_access=manifest["customer_apply_access"],
    )
    if untagged_resources:
        manifest["ownership_inventory"] = {
            "version": 1,
            "source": "TENANT_ISOLATED_HTTP_STATE",
            "untaggable_resources": [
                {"address": item.address, "resource_type": item.resource_type}
                for item in untagged_resources
            ],
        }
    return manifest


def has_complete_pricing_evidence(manifest: dict[str, Any]) -> bool:
    """Require intact, fresh, region-bound evidence before plan approval/apply."""
    pricing = manifest.get("pricing_evidence")
    target = manifest.get("target")
    digests = manifest.get("digests")
    return (
        pricing_evidence_document_is_valid(pricing)
        and pricing.get("status") == "COMPLETE"
        and isinstance(target, dict)
        and pricing.get("region") == target.get("region")
        and manifest.get("pricing") == pricing_evidence_safe_summary(pricing)
        and isinstance(digests, dict)
        and digests.get("pricing_evidence_sha256") == pricing.get("evidence_sha256")
        and digests.get("pricing_context_sha256") == pricing.get("pricing_context_sha256")
        and digests.get("plan_json_sha256") == pricing.get("plan_json_sha256")
        and pricing_evidence_is_fresh(pricing.get("captured_at"))
    )


def policy_allows_human_review(policy: GeneratedPlanPolicyResult) -> bool:
    return (
        policy.human_approval_required
        and policy.verdict.value
        in {
            "REVIEW_REQUIRED",
            "ELIGIBLE_FOR_HUMAN_REVIEW",
        }
        and all(
            isinstance(finding.severity, str) and finding.severity.lower() == "review"
            for finding in policy.findings
        )
    )
