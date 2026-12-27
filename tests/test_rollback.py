"""One-click rollback: the previous healthy deploy's build and settings, planned again."""

from __future__ import annotations

from datetime import timedelta

import pytest
from davdeploy.models import GeneratedPlanRun
from davdeploy.nova_plan_codebuild import NovaPlanBuildError, _bound_rollback
from test_generated_plan_review import make_submitted_revision
from test_nova_lifecycle_updates import _apply, _ready_with_artifact
from test_nova_plan_runs import service_with_dispatcher
from test_product import founder, workspace_admin

BUILD_OLD = "11111111-1111-4111-8111-111111111111"
BUILD_NEW = "22222222-2222-4222-8222-222222222222"


def _deploy(service, db, project, revision, key, *, build, minutes, index, state="APPLIED_HEALTHY"):
    run, artifact = _ready_with_artifact(service, db, revision, key, expires_in=timedelta(days=5),
                                         manifest_sha256=str(index) * 64)
    run.request_document = {**run.request_document, "source_artifact_run_id": build}
    db.commit()
    return run, _apply(db, project, revision, artifact, state=state, minutes=minutes, index=index)


def test_a_rollback_plans_the_previous_healthy_build_and_settings():
    service, db, _, _ = service_with_dispatcher()
    project, _, revision = make_submitted_revision(service)
    _deploy(service, db, project, revision, "rollback-deploy-0001", build=BUILD_OLD, minutes=-60, index=1)
    service.set_app_health_path(workspace_admin(), project.id, "/home")
    _, healthy_new = _deploy(service, db, project, revision, "rollback-deploy-0002", build=BUILD_NEW, minutes=-5,
                             index=2)

    view = service.request_rollback_plan(founder(), project.id, "rollback-request-0001")
    fresh = db.get(GeneratedPlanRun, view["id"])
    document = fresh.request_document
    assert document["source_artifact_run_id"] == BUILD_OLD
    assert "health_path" not in (document.get("app_settings") or {})
    assert document["rollback_of_apply_run_id"] != healthy_new.id
    assert _bound_rollback(document) == {"rollback_of_apply_run_id"}
    # A replan of a rollback keeps the earlier settings: they are the point.
    assert not service._binds_older_settings(fresh)
    # The same click again is the same request.
    again = service.request_rollback_plan(founder(), project.id, "rollback-request-0001")
    assert again["id"] == view["id"]


def test_after_a_failed_deploy_the_rollback_targets_the_last_healthy_one():
    service, db, _, _ = service_with_dispatcher()
    project, _, revision = make_submitted_revision(service)
    _, healthy = _deploy(service, db, project, revision, "rollback-deploy-0003", build=BUILD_OLD, minutes=-60,
                         index=1)
    service.set_app_health_path(workspace_admin(), project.id, "/broken")
    _deploy(service, db, project, revision, "rollback-deploy-0004", build=BUILD_NEW, minutes=-5, index=2,
            state="RECONCILIATION_REQUIRED")
    view = service.request_rollback_plan(founder(), project.id, "rollback-request-0002")
    document = db.get(GeneratedPlanRun, view["id"]).request_document
    assert document["rollback_of_apply_run_id"] == healthy.id
    assert document["source_artifact_run_id"] == BUILD_OLD


def test_there_is_nothing_to_roll_back_to_without_an_earlier_healthy_deploy():
    service, db, _, _ = service_with_dispatcher()
    project, _, revision = make_submitted_revision(service)
    with pytest.raises(ValueError, match="nothing is deployed"):
        service.request_rollback_plan(founder(), project.id, "rollback-request-0003")
    _deploy(service, db, project, revision, "rollback-deploy-0005", build=BUILD_OLD, minutes=-5, index=1)
    with pytest.raises(ValueError, match="no earlier healthy deploy"):
        service.request_rollback_plan(founder(), project.id, "rollback-request-0004")


def test_the_runner_accepts_only_a_well_formed_rollback_binding():
    assert _bound_rollback({}) == set()
    with pytest.raises(NovaPlanBuildError):
        _bound_rollback({"rollback_of_apply_run_id": "not-a-uuid"})


def test_a_rollback_never_reaches_past_a_teardown():
    service, db, _, _ = service_with_dispatcher()
    project, _, revision = make_submitted_revision(service)
    _deploy(service, db, project, revision, "rollback-deploy-0006", build=BUILD_OLD, minutes=-90, index=1)
    _apply(db, project, revision, None, state="DESTROYED_VERIFIED", minutes=-60, index=2)
    service.set_app_health_path(workspace_admin(), project.id, "/home")
    _deploy(service, db, project, revision, "rollback-deploy-0007", build=BUILD_NEW, minutes=-5, index=3)
    with pytest.raises(ValueError, match="no earlier healthy deploy"):
        service.request_rollback_plan(founder(), project.id, "rollback-request-0005")
