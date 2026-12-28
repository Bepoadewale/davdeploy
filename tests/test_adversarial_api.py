"""Adversarial checks through the real HTTP app.

Each test plays an attacker: another workspace, a tampered plan, a member without the
role, two applies at once, a worker that died mid-step, a forged callback, and secrets
that must never reach a log.
"""

from __future__ import annotations

import logging
import re
from datetime import timedelta

import pytest
import test_product
from davdeploy.main import app, product_service, session
from davdeploy.security import Principal, verify_token
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from test_generated_plan_review import make_submitted_revision
from test_nova_lifecycle_updates import _apply, _ready_with_artifact
from test_nova_plan_runs import service_with_dispatcher

OWNER = Principal("user-founder", "org-demo", "administrator")
INTRUDER = Principal("user-intruder", "org-intruder", "administrator")


def _shared_engine(_url):
    """One in-memory database that the app's worker threads share with the test."""
    engine = create_engine("sqlite+pysqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    return engine


@pytest.fixture
def victim(monkeypatch):
    """A workspace with a deployed project, its plan, saved plan and deploy."""
    monkeypatch.setattr(test_product, "make_engine", _shared_engine)
    service, db, _, _ = service_with_dispatcher()
    project, connection, revision = make_submitted_revision(service)
    run, artifact = _ready_with_artifact(service, db, revision, "adversarial-plan-0001",
                                         expires_in=timedelta(days=5), manifest_sha256="1" * 64)
    applied = _apply(db, project, revision, artifact, state="APPLIED_HEALTHY", minutes=-30, index=1)
    ids = {"project": project.id, "connection": getattr(connection, "id", None) or project.id,
           "revision": revision.id, "run": run.id, "artifact": artifact.id, "apply": applied.id}
    yield service, db, ids
    app.dependency_overrides.clear()


def _as(service, db, principal):
    app.dependency_overrides[product_service] = lambda: service
    app.dependency_overrides[session] = lambda: db
    app.dependency_overrides[verify_token] = lambda: principal
    return TestClient(app, raise_server_exceptions=False)


def _id_for(name: str, ids: dict[str, str]) -> str:
    for key, value in (("connection", "connection"), ("artifact", "artifact"), ("apply", "apply"),
                       ("revision", "revision"), ("run", "run"), ("project", "project")):
        if key in name:
            return ids[value]
    return ids["project"]


# Paths that answer anyone by design, each with its own check elsewhere: public blog and
# health pages, signed webhooks, and runner routes that authenticate with AWS credentials.
_PUBLIC = re.compile(r"^/(healthz|status|metrics|$)|/blog|/push-webhooks/|/github/webhooks|terraform-state|"
                     r"runner-credentials|/nova-apply-runner|/invitations/.*/accept")


def _sweep(client, ids, methods):
    """Every id-bearing route, with the victim's ids, answered as one caller."""
    answers = {}
    for route in app.routes:
        if not isinstance(route, APIRoute) or "{" not in route.path or _PUBLIC.search(route.path):
            continue
        path = re.sub(r"\{([^}:]+)(:[^}]*)?\}", lambda m: _id_for(m.group(1), ids), route.path)
        for method in sorted(route.methods & methods):
            response = client.request(method, path, json={})
            answers[f"{method} {route.path}"] = response
    return answers


def test_another_workspace_reaches_nothing_by_id(victim):
    service, db, ids = victim
    secret_ids = set(ids.values())
    answers = _sweep(_as(service, db, INTRUDER), ids, {"GET", "POST", "PUT", "PATCH", "DELETE"})
    assert len(answers) >= 75
    reached = [f"{name} -> {response.status_code}" for name, response in answers.items()
               if response.status_code < 300 or any(value in response.text for value in secret_ids)]
    assert reached == []

    # The same reads as the owner succeed, so the sweep reaches real records.
    owner = _sweep(_as(service, db, OWNER), ids, {"GET"})
    found = {name for name, response in owner.items() if response.status_code == 200}
    assert {"GET /api/v1/projects/{project_id}/push-deploy", "GET /api/v1/generated-plan-artifacts/{artifact_id}",
            "GET /api/v1/projects/{project_id}/generated-plan-apply-runs"} <= found
    assert len(found) > 15


# Secrets never reach a log or a response.

MARKER = "canary-secret-value-7f3a9c"


def _settings_project(monkeypatch):
    monkeypatch.setattr(test_product, "make_engine", _shared_engine)
    from test_app_settings import _service

    service, db, project, fake = _service()
    return service, db, project, fake


def test_a_secret_value_reaches_no_log_and_no_response(monkeypatch, caplog):
    service, db, project, fake = _settings_project(monkeypatch)
    client = _as(service, db, Principal("user-administrator", project.organization_id, "administrator"))
    caplog.set_level(logging.DEBUG)
    base = f"/api/v1/projects/{project.id}/app-settings/secrets/API_KEY"
    answers = [
        client.put(base, json={"value": MARKER}),
        client.put(base, json={"value": MARKER + "x" * 16384}),  # too long: a validation error
        client.put(base, json={"value": MARKER, "extra": MARKER}),
        client.put(base, json=[MARKER]),
        client.put(f"/api/v1/projects/{project.id}/app-settings/secrets/bad name", json={"value": MARKER}),
    ]
    app.dependency_overrides.clear()
    assert answers[0].status_code == 200 and MARKER in fake.secrets.values()
    assert [answer.status_code for answer in answers[1:]] == [422, 200, 422, 409]
    assert not [answer.text for answer in answers if MARKER in answer.text]
    assert MARKER not in caplog.text


# A tampered or unauthorised approval, and two deploys at once.

def test_an_approval_must_name_the_exact_plan_and_come_from_an_administrator(victim):
    service, db, ids = victim
    path = f"/api/v1/generated-plan-artifacts/{ids['artifact']}/approve"
    developer = _as(service, db, Principal("user-developer", "org-demo", "developer"))
    assert developer.post(path, json={"manifest_sha256": "1" * 64}).status_code == 403
    admin = _as(service, db, OWNER)
    for digest in ("2" * 64, "1" * 63, "1" * 64 + "0", "../" + "1" * 61):
        assert admin.post(path, json={"manifest_sha256": digest}).status_code in {400, 409, 422}
    from davdeploy.models import GeneratedPlanApproval

    assert db.query(GeneratedPlanApproval).count() == 0


@pytest.mark.parametrize("state,blocked", [
    ("QUEUED", True), ("DISPATCHING", True), ("BUILD_STARTED", True),
    ("APPLIED_HEALTHY", False), ("APPLIED_UNHEALTHY", False), ("FAILED", False),
])
def test_one_deploy_of_a_project_at_a_time(victim, state, blocked):
    service, db, ids = victim
    from davdeploy.models import GeneratedPlanApplyRun, GeneratedPlanArtifact

    db.get(GeneratedPlanApplyRun, ids["apply"]).state = state
    db.commit()
    artifact = db.get(GeneratedPlanArtifact, ids["artifact"])
    if blocked:
        with pytest.raises(ValueError, match="another deploy of this project is running"):
            service._require_no_apply_in_flight(artifact)
    else:
        service._require_no_apply_in_flight(artifact)


def test_another_projects_deploy_does_not_block_this_one(victim):
    from types import SimpleNamespace

    from davdeploy.models import GeneratedPlanApplyRun

    service, db, ids = victim
    db.get(GeneratedPlanApplyRun, ids["apply"]).state = "BUILD_STARTED"
    db.commit()
    other = service.create_project(OWNER, "another-project", "https://github.com/example/other", "main")
    service._require_no_apply_in_flight(SimpleNamespace(organization_id="org-demo", project_id=other.id))


# A forged callback.

def test_a_forged_push_webhook_is_refused_and_its_secret_is_never_logged(victim, monkeypatch, caplog):
    import hashlib
    import hmac
    import json

    from davdeploy.models import PushDeployment

    service, db, ids = victim
    monkeypatch.setattr(service, "_wake_worker", lambda *args: None)
    issued = service.push_deploys.configure(OWNER, ids["project"], auto_apply=True)
    hook = issued["payload_url"].rsplit("/", 1)[1]
    body = json.dumps({"ref": "refs/heads/main", "after": "a" * 40,
                       "repository": {"full_name": "example/nova-artifact"}}).encode()
    client = _as(service, db, INTRUDER)
    caplog.set_level(logging.DEBUG)

    def deliver(signature, delivery, hook_id=hook):
        return client.post(f"/api/v1/push-webhooks/{hook_id}", content=body, headers={
            "X-GitHub-Event": "push", "X-GitHub-Delivery": delivery, "X-Hub-Signature-256": signature,
            "Content-Type": "application/json"})

    good = "sha256=" + hmac.new(issued["secret"].encode(), body, hashlib.sha256).hexdigest()
    forged = "sha256=" + hmac.new(b"guess", body, hashlib.sha256).hexdigest()
    assert deliver(forged, "d-1").status_code == 401
    assert deliver("", "d-2").status_code in {401, 422}
    assert deliver(good, "d-3", hook_id="0" * 32).status_code == 401
    assert db.query(PushDeployment).count() == 0
    assert deliver(good, "d-4").status_code in {200, 202}
    assert db.query(PushDeployment).count() == 1
    assert issued["secret"] not in caplog.text
