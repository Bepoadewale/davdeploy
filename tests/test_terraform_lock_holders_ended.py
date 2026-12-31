"""A stopped apply build must not hold its plan's Terraform lock for the credential's hour.

Release 4's interruption drill stopped an apply build mid-run. Its lock stayed, recorded
under the plan run and plan build, and the recovery plan and the teardown plan both failed
with a bare "Terraform plan rejected" until the lock expired.
"""

from datetime import UTC, datetime, timedelta

import pytest
from davdeploy import main
from davdeploy.models import GeneratedPlanApplyRun, GeneratedPlanRun, TerraformStateLock
from fastapi import HTTPException

from tests.test_terraform_state import ORG, PROJECT, _FakeS3, _lock_bytes, _state_storage

PLAN_BUILD = "fixed-plan:plan-build"
APPLY_BUILD = "fixed-apply:apply-build"


class _CodeBuild:
    def __init__(self, statuses):
        self.statuses = statuses
        self.calls = []

    def batch_get_builds(self, *, ids):
        self.calls.append(list(ids))
        return {"builds": [
            {"id": build_id, "projectName": build_id.split(":")[0], "buildStatus": self.statuses[build_id]}
            for build_id in ids if build_id in self.statuses
        ]}


def _held_lock(monkeypatch, *, apply_state, statuses, expired=False, retried_build=None):
    monkeypatch.setenv("DAVDEPLOY_NOVA_PLAN_PROJECT", "fixed-plan")
    _engine, db, state, storage = _state_storage(_FakeS3())
    db.add(GeneratedPlanRun(
        id="plan-run", organization_id=ORG, project_id=PROJECT, revision_id="revision",
        requester_subject="founder", idempotency_key_sha256="b" * 64, request_sha256="c" * 64,
        request_document={}, runner_run_id="plan-runner", revision_sha256="d" * 64,
        state="PLAN_READY_REVIEW_ONLY", codebuild_project="fixed-plan", codebuild_build_id=PLAN_BUILD,
        input_key="in.json", result_key="out.json",
    ))
    if apply_state:
        db.add(GeneratedPlanApplyRun(
            id="apply-run", organization_id=ORG, project_id=PROJECT, revision_id="revision",
            source_plan_run_id="plan-runner", artifact_id="artifact", approval_id="approval",
            requester_subject="admin", idempotency_key_sha256="4" * 64, request_sha256="5" * 64,
            manifest_sha256="6" * 64, runner_run_id="apply-runner", codebuild_idempotency_token="t" * 64,
            codebuild_project="fixed-apply",
            codebuild_build_id=None if apply_state == "DISPATCHING" else APPLY_BUILD,
            state=apply_state, request_document={},
        ))
    db.commit()
    # The apply build's state credential is bound to the plan run, so its lock names the plan build.
    storage.lock(state_id=state.id, run_id="plan-run", build_id=PLAN_BUILD, raw=_lock_bytes(),
                 expires_at=datetime.now(UTC) + timedelta(hours=1))
    if retried_build:
        # The recovery plan retries the same plan run, which records its new build.
        db.get(GeneratedPlanRun, "plan-run").codebuild_build_id = retried_build
        db.commit()
    if expired:
        db.get(TerraformStateLock, state.id).expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    codebuild = _CodeBuild(statuses)
    monkeypatch.setattr(main.boto3, "client", lambda name, **_kw: codebuild)
    return db, state, storage, codebuild


def test_lock_of_a_stopped_apply_is_released_before_it_expires(monkeypatch):
    db, state, storage, codebuild = _held_lock(
        monkeypatch, apply_state="RECONCILIATION_REQUIRED",
        statuses={PLAN_BUILD: "SUCCEEDED", APPLY_BUILD: "STOPPED"},
    )
    main._reclaim_expired_terraform_lock(state.id, db, storage)
    assert db.get(TerraformStateLock, state.id) is None
    assert codebuild.calls == [sorted([PLAN_BUILD, APPLY_BUILD])]


def test_lock_is_released_when_the_plan_run_was_retried_in_place(monkeypatch):
    db, state, storage, codebuild = _held_lock(
        monkeypatch, apply_state="RECONCILIATION_REQUIRED", retried_build="fixed-plan:retry-build",
        statuses={PLAN_BUILD: "SUCCEEDED", APPLY_BUILD: "STOPPED"},
    )
    main._reclaim_expired_terraform_lock(state.id, db, storage)
    assert db.get(TerraformStateLock, state.id) is None
    assert codebuild.calls == [sorted([PLAN_BUILD, APPLY_BUILD])]


@pytest.mark.parametrize(
    ("apply_state", "statuses"),
    [
        ("BUILD_STARTED", {PLAN_BUILD: "SUCCEEDED", APPLY_BUILD: "IN_PROGRESS"}),
        ("DISPATCHING", {PLAN_BUILD: "SUCCEEDED"}),
        ("RECONCILIATION_REQUIRED", {PLAN_BUILD: "SUCCEEDED"}),  # CodeBuild did not report the apply
        (None, {PLAN_BUILD: "IN_PROGRESS"}),
    ],
)
def test_lock_with_a_possibly_live_holder_stays(monkeypatch, apply_state, statuses):
    db, state, storage, _ = _held_lock(monkeypatch, apply_state=apply_state, statuses=statuses)
    main._reclaim_expired_terraform_lock(state.id, db, storage)
    assert db.get(TerraformStateLock, state.id) is not None


def test_expired_lock_keeps_its_exact_owner_rules(monkeypatch):
    db, state, storage, _ = _held_lock(
        monkeypatch, apply_state=None, statuses={PLAN_BUILD: "IN_PROGRESS"}, expired=True,
    )
    with pytest.raises(HTTPException) as refused:
        main._reclaim_expired_terraform_lock(state.id, db, storage)
    assert refused.value.status_code == 409
    assert db.get(TerraformStateLock, state.id) is not None


def test_expired_lock_of_a_retried_plan_run_is_released(monkeypatch):
    db, state, storage, _ = _held_lock(
        monkeypatch, apply_state=None, retried_build="fixed-plan:retry-build",
        statuses={PLAN_BUILD: "SUCCEEDED"}, expired=True,
    )
    main._reclaim_expired_terraform_lock(state.id, db, storage)
    assert db.get(TerraformStateLock, state.id) is None


def test_lock_stays_while_a_stopped_apply_may_still_save_its_state(monkeypatch):
    db, state, storage, _ = _held_lock(
        monkeypatch, apply_state="RECONCILIATION_REQUIRED",
        statuses={PLAN_BUILD: "SUCCEEDED", APPLY_BUILD: "STOPPED"},
    )
    stopped = db.get(GeneratedPlanApplyRun, "apply-run")
    stopped.error_code, stopped.finished_at = "APPLY_BUILD_FAILED", datetime.now(UTC)
    db.commit()
    main._reclaim_expired_terraform_lock(state.id, db, storage)
    assert db.get(TerraformStateLock, state.id) is not None
    stopped.finished_at = datetime.now(UTC) - timedelta(minutes=6)
    db.commit()
    main._reclaim_expired_terraform_lock(state.id, db, storage)
    assert db.get(TerraformStateLock, state.id) is None
