"""Run one authenticated hosted Nova plan smoke for an already submitted review.

This requests and verifies a review-only plan. It never approves, applies, or destroys it.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
import uuid
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from davdeploy.cli_auth import load_session, request_url, resolve_token
from davdeploy.client import ProductApiClient

TERMINAL_FAILURES = {"FAILED", "RECONCILIATION_REQUIRED", "PLAN_RESULT_RECONCILIATION_REQUIRED"}
READY_STATE = "PLAN_READY_REVIEW_ONLY"
HOSTED_API_HOST = "api.davdeploy.tech"


def validate_hosted_api_url(api_url: str) -> None:
    parsed = urlsplit(api_url)
    if (
        parsed.scheme != "https"
        or parsed.hostname != HOSTED_API_HOST
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            f"hosted plan smoke only accepts https://{HOSTED_API_HOST}; no request was made"
        )


def run_smoke(
    client: ProductApiClient,
    *,
    revision_id: str,
    idempotency_key: str,
    timeout_seconds: int = 1200,
    poll_seconds: int = 15,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Request one plan for a submitted digest and wait for its safe terminal status."""
    try:
        revision_id = str(uuid.UUID(revision_id))
    except (TypeError, ValueError, AttributeError) as error:
        raise ValueError("revision ID must be a UUID") from error
    if not re.fullmatch(r"[A-Za-z0-9._:-]{16,200}", idempotency_key):
        raise ValueError("Idempotency-Key must contain 16-200 safe characters")
    if timeout_seconds < 1 or poll_seconds < 1:
        raise ValueError("timeout and poll intervals must be positive")

    revision = client.request("GET", f"/api/v1/customer-plan-revisions/{revision_id}")
    if revision.get("state") != "SUBMITTED":
        raise ValueError("hosted plan smoke requires a submitted, unapproved customer revision")
    digest = revision.get("content_digest")
    if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError("submitted revision has no valid content digest")

    run = client.request(
        "POST",
        f"/api/v1/customer-plan-revisions/{revision_id}/generated-plan-runs",
        {"content_digest": digest, "mode": "apply"},
        idempotent=True,
        idempotency_key=idempotency_key,
    )
    run_id = run.get("id")
    if not isinstance(run_id, str) or not run_id:
        raise RuntimeError("hosted plan smoke did not return a run identifier")

    deadline = time.monotonic() + timeout_seconds
    while True:
        current = client.request("GET", f"/api/v1/generated-plan-runs/{run_id}")
        state = current.get("state")
        if state == READY_STATE:
            artifact_id = current.get("artifact_id")
            if not isinstance(artifact_id, str) or not artifact_id:
                raise RuntimeError("hosted plan smoke reached ready state without a plan artifact")
            return {
                "revision_id": revision_id,
                "run_id": run_id,
                "state": state,
                "artifact_id": artifact_id,
                "proposal_sha256": current.get("proposal_sha256"),
                "execution_boundary": current.get("execution_boundary"),
            }
        if state in TERMINAL_FAILURES:
            raise RuntimeError(
                f"Hosted plan smoke ended in {state}; run_id={run_id}; "
                f"error_code={current.get('error_code') or 'unavailable'}. "
                "Inspect this run before retrying; do not create a second run for this candidate."
            )
        if time.monotonic() >= deadline:
            raise TimeoutError(
                f"Hosted plan smoke is still {state or 'unknown'}; run_id={run_id}. "
                "Inspect this run before retrying; reuse the same idempotency key."
            )
        sleep(poll_seconds)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Request one authenticated hosted Nova plan for a submitted review; never apply."
    )
    parser.add_argument("--revision-id", required=True)
    parser.add_argument(
        "--idempotency-key", required=True, help="Reuse this key for this release candidate."
    )
    parser.add_argument("--confirmation", required=True, help="Type PLAN_ONLY_HOSTED_SMOKE.")
    parser.add_argument("--timeout-seconds", type=int, default=1200)
    parser.add_argument("--poll-seconds", type=int, default=15)
    return parser


def main() -> None:
    args = _parser().parse_args()
    if args.confirmation != "PLAN_ONLY_HOSTED_SMOKE":
        raise SystemExit("Confirmation did not match; no hosted request was made.")
    explicit_token = os.environ.get("DAVDEPLOY_TOKEN")
    session = load_session() if not explicit_token else None
    api_url = os.environ.get("DAVDEPLOY_API_URL") or (session.api_url if session else None)
    if not api_url:
        raise SystemExit("Sign in with `davdeploy auth login` before running the hosted smoke.")
    try:
        validate_hosted_api_url(api_url)
    except ValueError as error:
        raise SystemExit(str(error)) from error
    try:
        token = resolve_token(explicit_token, api_url=api_url)
    except RuntimeError as error:
        raise SystemExit(str(error)) from error
    if not token:
        raise SystemExit("Sign in with `davdeploy auth login` before running the hosted smoke.")

    client = ProductApiClient(request_url(explicit_token, api_url), token)
    try:
        result = run_smoke(
            client,
            revision_id=args.revision_id,
            idempotency_key=args.idempotency_key,
            timeout_seconds=args.timeout_seconds,
            poll_seconds=args.poll_seconds,
        )
    except (RuntimeError, TimeoutError, ValueError) as error:
        raise SystemExit(str(error)) from error
    finally:
        client.client.close()
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
