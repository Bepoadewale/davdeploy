"""Build a customer's static website in isolation and verify what it produced.

The site builder is a CodeBuild project whose role can only write its own logs.
It clones a public repository at a verified commit. When ``package.json`` has a
``build`` script it installs dependencies and runs it, then takes the first of
``dist``, ``build``, ``out``, ``public`` or ``_site`` holding an ``index.html``.
Otherwise it takes the repository's own files. It uploads one tar archive
through one presigned PUT URL. Nothing it reports is trusted: the control
plane reads the one object version at the run's own key and verifies every
file itself before the site can be planned.
"""

from __future__ import annotations

import re
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from davdeploy.static_site_archive import (
    MAX_SITE_ARCHIVE_BYTES,
    StaticSiteArchiveError,
    verify_site_archive,
)

SITE_ARCHIVE_NAME = "site.tar"
ARTIFACT_KIND = "static-site"
# Long enough for a queued build plus a slow dependency install; the URL names one key.
UPLOAD_URL_SECONDS = 2 * 60 * 60
_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,80}")


class StaticSiteBuildError(ValueError):
    """The built site is missing, ambiguous or not the site it claims to be."""


def site_artifact_key(connection_id: str, project_id: str, plan_digest: str, run_id: str) -> str:
    if not all(_ID_RE.fullmatch(value or "") for value in (connection_id, project_id, run_id)) or not re.fullmatch(
        r"[a-f0-9]{64}", plan_digest or ""
    ):
        raise StaticSiteBuildError("site build identity is invalid")
    return (f"davdeploy/customer/{connection_id}/projects/{project_id}/"
            f"artifacts/{plan_digest}/{run_id}/{SITE_ARCHIVE_NAME}")


def site_build_overrides(
    s3: Any,
    *,
    bucket: str,
    key: str,
    repository: str,
    commit: str,
    source_provider: str = "github_public",
    source_access_token: str | None = None,
) -> list[dict[str, str]]:
    """The builder's only inputs: what to build, and one URL to put the result."""
    if not re.fullmatch(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository or "") or not re.fullmatch(
        r"[a-f0-9]{40}", commit or ""
    ):
        raise StaticSiteBuildError("site build source is invalid")
    url = s3.generate_presigned_url(
        "put_object", Params={"Bucket": bucket, "Key": key}, ExpiresIn=UPLOAD_URL_SECONDS,
    )
    overrides = [
        {"name": "DAVDEPLOY_SOURCE_REPOSITORY", "value": repository, "type": "PLAINTEXT"},
        {"name": "DAVDEPLOY_SOURCE_COMMIT", "value": commit, "type": "PLAINTEXT"},
        {"name": "DAVDEPLOY_SOURCE_PROVIDER", "value": source_provider, "type": "PLAINTEXT"},
        {"name": "DAVDEPLOY_SITE_UPLOAD_URL", "value": url, "type": "PLAINTEXT"},
        {"name": "DAVDEPLOY_SITE_MAX_BYTES", "value": str(MAX_SITE_ARCHIVE_BYTES), "type": "PLAINTEXT"},
    ]
    if source_provider == "github_app":
        if not source_access_token:
            raise StaticSiteBuildError("private GitHub source access is unavailable")
        overrides.append(
            {"name": "DAVDEPLOY_GITHUB_INSTALLATION_TOKEN", "value": source_access_token, "type": "PLAINTEXT"}
        )
    elif source_access_token is not None:
        raise StaticSiteBuildError("unexpected private source access token")
    return overrides


def start_site_build(
    codebuild: Any,
    s3: Any,
    environment: dict[str, Any],
    *,
    project: str,
    source_access_token: str | None = None,
) -> dict[str, Any]:
    """Start the builder in the customer's account for one build-artifact run; returns the CodeBuild build.

    ``codebuild`` is a build session of the connection's deploy role (customer_builds.py),
    and ``project`` is that connection stack's builder.
    """
    uri = str(environment.get("DAVDEPLOY_SERVERLESS_ARTIFACT_S3_URI") or "")
    if not project or not uri.startswith("s3://"):
        raise StaticSiteBuildError("the static site builder is not configured")
    bucket, key = uri[5:].split("/", 1)
    expected = site_artifact_key(
        str(environment.get("DAVDEPLOY_CUSTOMER_CONNECTION_ID") or ""),
        str(environment.get("DAVDEPLOY_CUSTOMER_PROJECT_ID") or ""),
        str(environment.get("DAVDEPLOY_CUSTOMER_PLAN_DIGEST") or ""),
        str(environment.get("DAVDEPLOY_EXECUTION_RUN_ID") or ""),
    )
    if key != expected or bucket != environment.get("TF_STATE_BUCKET"):
        raise StaticSiteBuildError("site artifact URI is outside its run scope")
    overrides = site_build_overrides(
        s3, bucket=bucket, key=key,
        repository=str(environment.get("DAVDEPLOY_CUSTOMER_SOURCE_REPOSITORY") or ""),
        commit=str(environment.get("DAVDEPLOY_CUSTOMER_SOURCE_COMMIT") or ""),
        source_provider=str(environment.get("DAVDEPLOY_CUSTOMER_SOURCE_PROVIDER") or "github_public"),
        source_access_token=source_access_token,
    )
    return codebuild.start_build(projectName=project, environmentVariablesOverride=overrides)["build"]


def _single_version(s3: Any, bucket: str, key: str) -> str:
    """The key is unique to one run, so exactly one version may exist."""
    try:
        listed = s3.list_object_versions(Bucket=bucket, Prefix=key, MaxKeys=5)
    except (BotoCoreError, ClientError):
        raise StaticSiteBuildError("the built site could not be listed") from None
    versions = [item for item in listed.get("Versions") or [] if item.get("Key") == key]
    markers = [item for item in listed.get("DeleteMarkers") or [] if item.get("Key") == key]
    if len(versions) != 1 or markers or listed.get("IsTruncated"):
        raise StaticSiteBuildError("the built site must be exactly one object version")
    version = versions[0].get("VersionId")
    if not isinstance(version, str) or not version or version == "null":
        raise StaticSiteBuildError("the built site has no immutable version")
    return version


def verify_built_site(s3: Any, *, bucket: str, key: str) -> dict[str, Any]:
    """Read the one uploaded version and verify it as a site, returning its receipt."""
    version = _single_version(s3, bucket, key)
    try:
        response = s3.get_object(Bucket=bucket, Key=key, VersionId=version)
    except (BotoCoreError, ClientError):
        raise StaticSiteBuildError("the built site could not be read") from None
    if response.get("VersionId") != version or not 0 < int(response.get("ContentLength") or 0) <= MAX_SITE_ARCHIVE_BYTES:
        raise StaticSiteBuildError("the built site is empty, oversized or changed")
    try:
        verified = verify_site_archive(response["Body"])
    except StaticSiteArchiveError as error:
        raise StaticSiteBuildError(f"the built site is not usable: {error}") from None
    finally:
        body = response.get("Body")
        if body is not None and hasattr(body, "close"):
            body.close()
    if verified.archive_bytes != int(response["ContentLength"]):
        raise StaticSiteBuildError("the built site length does not match its object")
    return {
        "artifact_s3_uri": f"s3://{bucket}/{key}",
        "artifact_version_id": version,
        "artifact_sha256": verified.archive_sha256,
        "artifact_size_bytes": verified.archive_bytes,
        "static_site": {
            "manifest_digest": verified.manifest_digest,
            "file_count": len(verified.files),
            "site_bytes": verified.site_bytes,
            "index_sha256": verified.index_sha256,
            "not_found_page": verified.has_not_found_page,
        },
    }
