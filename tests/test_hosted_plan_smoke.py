from __future__ import annotations

import json

import httpx
import pytest
from davdeploy.client import ProductApiClient
from davdeploy.hosted_plan_smoke import run_smoke, validate_hosted_api_url

REVISION_ID = "94d46479-0000-4000-8000-000000000001"
IDEMPOTENCY_KEY = "paid-readiness-release-1-smoke"
DIGEST = "a" * 64


def test_smoke_requests_one_review_only_plan_and_never_approves_or_applies():
    calls: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        path = request.url.path
        if request.method == "GET" and path.endswith(f"/customer-plan-revisions/{REVISION_ID}"):
            return httpx.Response(200, json={"state": "SUBMITTED", "content_digest": DIGEST})
        if request.method == "POST" and path.endswith("/generated-plan-runs"):
            return httpx.Response(202, json={"id": "plan-run-1", "state": "QUEUED"})
        if request.method == "GET" and path.endswith("/generated-plan-runs/plan-run-1"):
            return httpx.Response(
                200,
                json={
                    "id": "plan-run-1",
                    "state": "PLAN_READY_REVIEW_ONLY",
                    "artifact_id": "artifact-1",
                    "proposal_sha256": "b" * 64,
                    "execution_boundary": "cannot apply or destroy resources",
                },
            )
        return httpx.Response(500, json={"detail": f"unexpected request {request.method} {path}"})

    api = ProductApiClient(
        "https://api.example.test",
        "test-token",
        client=httpx.Client(transport=httpx.MockTransport(respond)),
    )
    result = run_smoke(
        api, revision_id=REVISION_ID, idempotency_key=IDEMPOTENCY_KEY, sleep=lambda _: None
    )

    assert result["state"] == "PLAN_READY_REVIEW_ONLY"
    assert result["artifact_id"] == "artifact-1"
    assert len(calls) == 3
    plan_request = calls[1]
    assert plan_request.headers["Idempotency-Key"] == IDEMPOTENCY_KEY
    assert json.loads(plan_request.content) == {"content_digest": DIGEST, "mode": "apply"}
    assert not any(
        "/approve" in request.url.path or "/apply" in request.url.path for request in calls
    )


def test_smoke_rejects_a_revision_that_has_not_been_submitted():
    calls: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request.method)
        return httpx.Response(200, json={"state": "DRAFT", "content_digest": DIGEST})

    api = ProductApiClient(
        "https://api.example.test",
        "test-token",
        client=httpx.Client(transport=httpx.MockTransport(respond)),
    )
    with pytest.raises(ValueError, match="submitted, unapproved"):
        run_smoke(api, revision_id=REVISION_ID, idempotency_key=IDEMPOTENCY_KEY)
    assert calls == ["GET"]


def test_client_uses_a_supplied_idempotency_key_for_safe_retries():
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        status = 503 if len(requests) == 1 else 202
        return httpx.Response(status, json={"id": "plan-run-1"})

    api = ProductApiClient(
        "https://api.example.test",
        "test-token",
        client=httpx.Client(transport=httpx.MockTransport(respond)),
    )
    api.sleep = lambda _: None
    result = api.request(
        "POST",
        f"/api/v1/customer-plan-revisions/{REVISION_ID}/generated-plan-runs",
        {"content_digest": DIGEST, "mode": "apply"},
        idempotent=True,
        idempotency_key=IDEMPOTENCY_KEY,
    )

    assert result["id"] == "plan-run-1"
    assert len(requests) == 2
    assert [request.headers["Idempotency-Key"] for request in requests] == [IDEMPOTENCY_KEY] * 2


def test_client_rejects_an_explicit_idempotency_key_on_an_unsafe_request():
    api = ProductApiClient("https://api.example.test", "test-token")
    with pytest.raises(ValueError, match="idempotent=True"):
        api.request("POST", "/api/v1/intents", {}, idempotency_key=IDEMPOTENCY_KEY)


def test_hosted_smoke_accepts_only_the_production_api_origin():
    validate_hosted_api_url("https://api.davdeploy.tech")
    with pytest.raises(ValueError, match="only accepts https://api.davdeploy.tech"):
        validate_hosted_api_url("https://attacker.example")
