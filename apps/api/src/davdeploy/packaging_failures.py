"""Why packaging failed, in the customer's words, read from the failed build's own log.

The packaging builds print a fixed marker before each step
(``DAVDEPLOY_STEP <name>``, at the start of a line, where a Dockerfile's or a
build script's own output never begins). The last marker is the step that
failed; each step has a fixed explanation and a fix. Only two pieces of the
build's own output are shown, both from the customer's public repository and
build: Docker's one-line failure ("process ... did not complete successfully:
exit code: 1") and the Lambda packager's own fixed refusal.
"""

from __future__ import annotations

import re
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

_STEP = re.compile(r"DAVDEPLOY_STEP ([a-z-]{1,20})\s*")
_DOCKER_FAILURE = re.compile(r"ERROR: failed to (?:build|solve): (?:failed to solve: )?(.{1,400})")
_LAMBDA_FAILURE = re.compile(r"Serverless artifact build failed: ([A-Za-z0-9 .,:;()'_/-]{1,240})\s*")
_PACKAGE_AGAIN = "then package again."

_STEPS: dict[str, dict[str, str]] = {
    "container-image": {
        "source": ("DavDeploy could not fetch the pinned commit from the repository. Check that the repository is "
                   f"still public and the commit is still on its branch, {_PACKAGE_AGAIN}"),
        "dockerfile": ("The repository has no Dockerfile at its root. DavDeploy builds the root Dockerfile for "
                       f"linux/amd64: add one, {_PACKAGE_AGAIN}"),
        "build": ("Building the Dockerfile failed{detail}. Make `docker build --platform linux/amd64 .` succeed "
                  f"from the repository root, {_PACKAGE_AGAIN}"),
        "size": ("The built image is larger than the 2 GiB DavDeploy accepts. Use a smaller base image or a "
                 f"multi-stage build, {_PACKAGE_AGAIN}"),
        "upload": "DavDeploy could not store the built image. Package again; if it keeps failing, contact support.",
    },
    "static-site": {
        "source": ("DavDeploy could not fetch the pinned commit from the repository. Check that the repository is "
                   f"still public and the commit is still on its branch, {_PACKAGE_AGAIN}"),
        "install": ("Installing the site's dependencies failed (`npm ci`, or `npm install` without a lockfile). "
                    f"Make sure they install cleanly with Node.js 22, {_PACKAGE_AGAIN}"),
        "build": f"`npm run build` failed. Make sure the site builds with Node.js 22, {_PACKAGE_AGAIN}",
        "site-root": ("No index.html was found to publish. After `npm run build` DavDeploy looks in dist, build, "
                      "out, public and _site; without a build script, at the repository root. Put index.html "
                      f"there, {_PACKAGE_AGAIN}"),
        "files": f"The site has no files to publish, {_PACKAGE_AGAIN}",
        "size": ("The packaged site is larger than the 250 MiB DavDeploy accepts. Remove large files from the "
                 f"published folder, {_PACKAGE_AGAIN}"),
        "upload": "DavDeploy could not store the packaged site. Package again; if it keeps failing, contact support.",
    },
}
_TIMED_OUT = ("Packaging took longer than DavDeploy allows and was stopped. Make the build faster (for example, "
              f"a smaller base image or fewer dependencies), {_PACKAGE_AGAIN}")


def _clean(text: str) -> str:
    """One printable line, without anything that looks like a URL's query string."""
    text = re.sub(r"[^\x20-\x7e]", " ", text)
    text = re.sub(r"https?://\S+", "<url>", text)
    return re.sub(r"\s+", " ", text).strip()[:240]


def packaging_failure_reason(kind: str, status: str, messages: list[str]) -> str | None:
    """The explanation for a failed packaging build, from its log lines; None if nothing is known."""
    if status == "TIMED_OUT":
        return _TIMED_OUT
    if kind == "lambda":
        for message in reversed(messages):
            refused = _LAMBDA_FAILURE.fullmatch(message.strip())
            if refused:
                return f"Packaging the function failed: {refused.group(1).rstrip('.')}. Fix it, {_PACKAGE_AGAIN}"
        return None
    steps = _STEPS.get(kind)
    marked = [match.group(1) for message in messages if (match := _STEP.fullmatch(message.strip()))]
    if steps is None or not marked or marked[-1] not in steps:
        return None
    detail = ""
    if marked[-1] == "build" and kind == "container-image":
        for message in reversed(messages):
            docker = _DOCKER_FAILURE.search(message)
            if docker:
                detail = f": {_clean(docker.group(1))}"
                break
    return steps[marked[-1]].format(detail=detail)


def read_build_log_lines(logs: Any, build: dict[str, Any], *, pages: int = 10) -> list[str]:
    """The failed build's marker and failure lines, from its own CloudWatch log stream."""
    location = build.get("logs") or {}
    group, stream = location.get("groupName"), location.get("streamName")
    if not isinstance(group, str) or not isinstance(stream, str):
        return []
    lines: list[str] = []
    for pattern in ('"DAVDEPLOY_STEP"', '"ERROR: failed to"', '"Serverless artifact build failed"'):
        token = None
        try:
            for _ in range(pages):
                response = logs.filter_log_events(
                    logGroupName=group, logStreamNames=[stream], filterPattern=pattern,
                    **({"nextToken": token} if token else {}),
                )
                lines.extend(str(event.get("message") or "") for event in response.get("events") or [])
                token = response.get("nextToken")
                if not token:
                    break
        except (BotoCoreError, ClientError, TypeError, ValueError):
            continue
    return lines
