"""Customer builds run in the customer's own AWS account.

A customer's Dockerfile or npm scripts are arbitrary code with internet access.
They run in CodeBuild projects that the customer's one DavDeploy connection stack
creates in their account (scripts/render_customer_nova_apply_role.py), under a
builder role that may only write its own logs. DavDeploy starts and reads those
builds from a session of the connection's deploy role that this module narrows to
the builder projects and their logs.

The builder receives the source and one presigned upload URL for the run's own
artifact key in DavDeploy's bucket; DavDeploy verifies what arrives there itself.
Completion events stay on the customer's event bus, so each started build queues
its own delayed poll on the worker queue until it finishes.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

BUILD_SESSION_PREFIX = "davdeploy-build-"
IMAGE_PROJECT_PREFIX = "davdeploy-image-build-"
SITE_PROJECT_PREFIX = "davdeploy-site-build-"
BUILDER_ROLE_PREFIX = "davdeployBuilder-"
BUILDS_POLICY_PREFIX = "davdeployNovaApplyBuilds-"
BUILD_CONTROL_ACTIONS = ("codebuild:BatchGetBuilds", "codebuild:BatchGetProjects", "codebuild:StartBuild",
                         "codebuild:StopBuild")
BUILD_LOG_ACTIONS = ("logs:FilterLogEvents",)
# Short limits: a build that runs longer is stopped by CodeBuild in the customer's account.
BUILD_TIMEOUT_MINUTES = 20
BUILD_QUEUED_TIMEOUT_MINUTES = 15
# At most this many of a connection's builds run at once; more wait in CodeBuild's queue.
BUILD_CONCURRENCY_LIMIT = 2
POLL_DELAY_SECONDS = 60
# Longer than queueing plus running, so a poll gives up only on a build that cannot be read.
MAX_POLL_ATTEMPTS = (BUILD_TIMEOUT_MINUTES + BUILD_QUEUED_TIMEOUT_MINUTES) * 60 // POLL_DELAY_SECONDS + 10
POLL_SOURCE = "davdeploy.customer-build-poll"
_CONNECTION = re.compile(r"[A-Za-z0-9-]{8,40}")
_ACCOUNT = re.compile(r"\d{12}")
_REGION = re.compile(r"[a-z]{2}(-[a-z]+)+-\d")

CONTAINER_IMAGE_BUILDSPEC = r"""version: 0.2
env:
  shell: bash
phases:
  build:
    commands:
      - |
        set -euo pipefail
        [[ "$DAVDEPLOY_SOURCE_REPOSITORY" =~ ^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]]
        [[ "$DAVDEPLOY_SOURCE_COMMIT" =~ ^[a-f0-9]{40}$ ]]
        [[ "$DAVDEPLOY_SOURCE_PROVIDER" == "github_public" || "$DAVDEPLOY_SOURCE_PROVIDER" == "github_app" ]]
        if [[ "$DAVDEPLOY_SOURCE_PROVIDER" == "github_app" ]]; then test -n "$DAVDEPLOY_GITHUB_INSTALLATION_TOKEN"; fi
        [[ "$DAVDEPLOY_IMAGE_UPLOAD_URL" =~ ^https://[a-z0-9.-]+\.s3(\.[a-z0-9-]+)?\.amazonaws\.com/ ]]
        [[ "$DAVDEPLOY_IMAGE_MAX_BYTES" =~ ^[0-9]+$ ]]
        # Each DAVDEPLOY_STEP line names the step that runs next; the control plane
        # explains a failure from the last one (packaging_failures.py).
        echo "DAVDEPLOY_STEP source"
        git init -q /tmp/source
        git -C /tmp/source remote add origin "$DAVDEPLOY_SOURCE_REPOSITORY"
        if [[ "$DAVDEPLOY_SOURCE_PROVIDER" == "github_app" ]]; then
          git_auth="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$DAVDEPLOY_GITHUB_INSTALLATION_TOKEN" | base64 -w 0)"
          GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=http.https://github.com/.extraheader GIT_CONFIG_VALUE_0="$git_auth" git -C /tmp/source fetch -q --depth 1 origin "$DAVDEPLOY_SOURCE_COMMIT"
          unset git_auth DAVDEPLOY_GITHUB_INSTALLATION_TOKEN
        else
          git -C /tmp/source fetch -q --depth 1 origin "$DAVDEPLOY_SOURCE_COMMIT"
        fi
        git -C /tmp/source -c advice.detachedHead=false checkout -q FETCH_HEAD
        test "$(git -C /tmp/source rev-parse HEAD)" = "$DAVDEPLOY_SOURCE_COMMIT"
        echo "DAVDEPLOY_STEP dockerfile"
        test -f /tmp/source/Dockerfile && test ! -L /tmp/source/Dockerfile
        echo "DAVDEPLOY_STEP build"
        docker buildx create --name davdeploy --driver docker-container --driver-opt image=public.ecr.aws/vend/moby/buildkit:buildx-stable-1 --use >/dev/null
        docker buildx build --platform linux/amd64 --provenance=false --sbom=false --output type=oci,dest=/tmp/image.tar /tmp/source
        echo "DAVDEPLOY_STEP size"
        test "$(stat -c %s /tmp/image.tar)" -le "$DAVDEPLOY_IMAGE_MAX_BYTES"
        echo "DAVDEPLOY_STEP upload"
        curl -fsS --retry 3 -X PUT --upload-file /tmp/image.tar "$DAVDEPLOY_IMAGE_UPLOAD_URL"
        echo "uploaded $(sha256sum /tmp/image.tar | cut -c1-64)"
"""

STATIC_SITE_BUILDSPEC = r"""version: 0.2
env:
  shell: bash
phases:
  install:
    runtime-versions:
      nodejs: 22
  build:
    commands:
      - |
        set -euo pipefail
        [[ "$DAVDEPLOY_SOURCE_REPOSITORY" =~ ^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]]
        [[ "$DAVDEPLOY_SOURCE_COMMIT" =~ ^[a-f0-9]{40}$ ]]
        [[ "$DAVDEPLOY_SOURCE_PROVIDER" == "github_public" || "$DAVDEPLOY_SOURCE_PROVIDER" == "github_app" ]]
        if [[ "$DAVDEPLOY_SOURCE_PROVIDER" == "github_app" ]]; then test -n "$DAVDEPLOY_GITHUB_INSTALLATION_TOKEN"; fi
        [[ "$DAVDEPLOY_SITE_UPLOAD_URL" =~ ^https://[a-z0-9.-]+\.s3(\.[a-z0-9-]+)?\.amazonaws\.com/ ]]
        [[ "$DAVDEPLOY_SITE_MAX_BYTES" =~ ^[0-9]+$ ]]
        # Each DAVDEPLOY_STEP line names the step that runs next (packaging_failures.py).
        echo "DAVDEPLOY_STEP source"
        git init -q /tmp/source
        git -C /tmp/source remote add origin "$DAVDEPLOY_SOURCE_REPOSITORY"
        if [[ "$DAVDEPLOY_SOURCE_PROVIDER" == "github_app" ]]; then
          git_auth="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$DAVDEPLOY_GITHUB_INSTALLATION_TOKEN" | base64 -w 0)"
          GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=http.https://github.com/.extraheader GIT_CONFIG_VALUE_0="$git_auth" git -C /tmp/source fetch -q --depth 1 origin "$DAVDEPLOY_SOURCE_COMMIT"
          unset git_auth DAVDEPLOY_GITHUB_INSTALLATION_TOKEN
        else
          git -C /tmp/source fetch -q --depth 1 origin "$DAVDEPLOY_SOURCE_COMMIT"
        fi
        git -C /tmp/source -c advice.detachedHead=false checkout -q FETCH_HEAD
        test "$(git -C /tmp/source rev-parse HEAD)" = "$DAVDEPLOY_SOURCE_COMMIT"
        cd /tmp/source
        SITE=.
        if [ -f package.json ] && node -e 'process.exit(((require("./package.json").scripts) || {}).build ? 0 : 1)'; then
          echo "DAVDEPLOY_STEP install"
          if [ -f package-lock.json ]; then npm ci --no-audit --no-fund; else npm install --no-audit --no-fund; fi
          echo "DAVDEPLOY_STEP build"
          npm run build
          SITE=""
          for candidate in dist build out public _site; do
            if [ -f "$candidate/index.html" ] && [ ! -L "$candidate" ]; then SITE="$candidate"; break; fi
          done
        fi
        echo "DAVDEPLOY_STEP site-root"
        test -n "$SITE" && test -f "$SITE/index.html"
        echo "site root: $SITE"
        cd "$SITE"
        # Regular files only; hidden paths stay out, except .well-known.
        { find . -type f | sed 's|^\./||' | grep -Ev '(^|/)\.' || true
          find . -type f -path './.well-known/*' | sed 's|^\./||' | grep -Ev '^\.well-known/(.*/)?\.' || true
        } | grep -v '^node_modules/' | LC_ALL=C sort > /tmp/site.files
        echo "DAVDEPLOY_STEP files"
        test -s /tmp/site.files
        tar --no-recursion --owner=0 --group=0 --numeric-owner --mtime=@0 --format=gnu -cf /tmp/site.tar -T /tmp/site.files
        echo "DAVDEPLOY_STEP size"
        test "$(stat -c %s /tmp/site.tar)" -le "$DAVDEPLOY_SITE_MAX_BYTES"
        echo "DAVDEPLOY_STEP upload"
        curl -fsS --retry 3 -X PUT --upload-file /tmp/site.tar "$DAVDEPLOY_SITE_UPLOAD_URL"
        echo "uploaded $(wc -l < /tmp/site.files) files, $(sha256sum /tmp/site.tar | cut -c1-64)"
"""


class CustomerBuildError(ValueError):
    """A build in the customer's account could not be started or read."""


def _scope(account_id: str, connection_id: str) -> None:
    if not _ACCOUNT.fullmatch(str(account_id)) or not _CONNECTION.fullmatch(str(connection_id)):
        raise CustomerBuildError("the connection's build scope is invalid")


def image_project(connection_id: str) -> str:
    return IMAGE_PROJECT_PREFIX + connection_id


def site_project(connection_id: str) -> str:
    return SITE_PROJECT_PREFIX + connection_id


def is_customer_build(build_id: str) -> bool:
    """A build of a connection stack's builder (``<project>:<uuid>``, or its ARN)."""
    project = str(build_id).rsplit("/", 1)[-1].split(":", 1)[0]
    return project.startswith((IMAGE_PROJECT_PREFIX, SITE_PROJECT_PREFIX))


def builds_policy_arn(account_id: str, connection_id: str) -> str:
    return f"arn:aws:iam::{account_id}:policy/{BUILDS_POLICY_PREFIX}{connection_id}"


def build_statements(account_id: str, connection_id: str) -> list[dict[str, Any]]:
    """Start, read and stop only this connection's two builders, and read only their logs."""
    _scope(account_id, connection_id)
    return [
        {"Effect": "Allow", "Action": list(BUILD_CONTROL_ACTIONS),
         "Resource": [f"arn:aws:codebuild:*:{account_id}:project/{prefix}{connection_id}"
                      for prefix in (IMAGE_PROJECT_PREFIX, SITE_PROJECT_PREFIX)]},
        {"Effect": "Allow", "Action": list(BUILD_LOG_ACTIONS),
         "Resource": [f"arn:aws:logs:*:{account_id}:log-group:/aws/codebuild/{prefix}{connection_id}:*"
                      for prefix in (IMAGE_PROJECT_PREFIX, SITE_PROJECT_PREFIX)]},
    ]


def build_session_policy(account_id: str, connection_id: str) -> dict[str, Any]:
    """The session policy: whatever the deploy role allows, this session can only run builds."""
    return {"Version": "2012-10-17", "Statement": build_statements(account_id, connection_id)}


class CustomerBuildSession:
    """A deploy-role session narrowed to one connection's builders, in one region."""

    def __init__(self, session: Any, region: str) -> None:
        self._session = session
        self.region = region

    def codebuild(self) -> Any:
        return self._session.client("codebuild", region_name=self.region)

    def logs(self) -> Any:
        return self._session.client("logs", region_name=self.region)


def assume_build_session(
    *, account_id: str, connection_id: str, external_id: str, sts: Any | None = None,
) -> Any:
    """A boto3 session of the connection's deploy role, limited by the build session policy."""
    _scope(account_id, connection_id)
    if not external_id:
        raise CustomerBuildError("the connection's external ID is unavailable")
    try:
        credentials = (sts or boto3.client("sts")).assume_role(
            RoleArn=f"arn:aws:iam::{account_id}:role/davdeployNovaApply-{connection_id}",
            RoleSessionName=f"{BUILD_SESSION_PREFIX}{connection_id[:8]}",
            ExternalId=external_id,
            DurationSeconds=900,
            Policy=json.dumps(build_session_policy(account_id, connection_id), separators=(",", ":")),
        )["Credentials"]
    except (BotoCoreError, ClientError):
        raise CustomerBuildError(
            "DavDeploy could not reach your AWS account to build. Update your DavDeploy connection stack "
            "and try again."
        ) from None
    return boto3.Session(
        aws_access_key_id=credentials["AccessKeyId"],
        aws_secret_access_key=credentials["SecretAccessKey"],
        aws_session_token=credentials["SessionToken"],
    )


def _has_project(session: Any, region: str, project: str) -> bool:
    try:
        found = session.client("codebuild", region_name=region).batch_get_projects(names=[project])
    except (BotoCoreError, ClientError):
        return False  # a region the account has not enabled, or no builder there
    return any(item.get("name") == project for item in found.get("projects") or [])


def locate_builder(session: Any, project: str, preferred_region: str,
                   regions: Callable[[], list[str]] | None = None) -> str:
    """The region of the connection stack that holds ``project``.

    Setup links leave the stack's region to the customer's console, so the builder
    is looked for in the deploy region first, then in every CodeBuild region.
    """
    if preferred_region and _REGION.fullmatch(preferred_region) and _has_project(session, preferred_region, project):
        return preferred_region
    candidates = [region for region in (regions or (lambda: boto3.Session().get_available_regions("codebuild")))()
                  if region != preferred_region]
    with ThreadPoolExecutor(max_workers=8) as pool:
        for region, found in zip(candidates, pool.map(lambda region: _has_project(session, region, project), candidates),
                                 strict=True):
            if found:
                return region
    raise CustomerBuildError(
        "Your DavDeploy connection stack has no builder yet. Update the stack with the latest template "
        "(Connections, then Update stack) and try again."
    )


def build_region(build: dict[str, Any]) -> str:
    """The region in a CodeBuild build ARN."""
    parts = str(build.get("arn") or "").split(":")
    if len(parts) < 4 or not _REGION.fullmatch(parts[3]):
        raise CustomerBuildError("the customer build has no region")
    return parts[3]


def enqueue_poll(build_id: str, *, region: str, attempt: int = 0, sqs: Any | None = None,
                 delay_seconds: int = POLL_DELAY_SECONDS) -> bool:
    """Ask the worker to read this build again after ``delay_seconds``."""
    queue = os.getenv("DAVDEPLOY_WORKER_QUEUE_URL", "")
    if not queue:
        return False
    message = {"source": POLL_SOURCE, "detail": {"build-id": build_id, "region": region, "attempt": attempt}}
    (sqs or boto3.client("sqs")).send_message(
        QueueUrl=queue, MessageBody=json.dumps(message, separators=(",", ":")), DelaySeconds=delay_seconds,
    )
    return True
