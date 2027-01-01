"""Changing, redeploying and tearing down a deployed customer plan."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from davdeploy.domain import InfrastructurePlanDecision
from davdeploy.models import AuditEvent, GeneratedPlanArtifact, GeneratedPlanRun
from davdeploy.service import revision_is_current
from sqlalchemy import select
from test_generated_plan_review import make_submitted_revision
from test_nova_plan_runs import _apply_history_run, service_with_dispatcher
from test_product import founder, workspace_admin


def _ready_with_artifact(service, db, revision, key, *, expires_in, mode="apply", manifest=None,
                         manifest_sha256="7" * 64):
    view = service.request_generated_plan_run(
        founder(), revision.id, revision.content_digest, key, mode=mode
    )
    run = db.get(GeneratedPlanRun, view["id"])
    artifact = GeneratedPlanArtifact(
        organization_id=run.organization_id, project_id=run.project_id,
        revision_id=revision.id, run_id=run.runner_run_id, target_account_id="123456789012",
        region="us-east-1", terraform_version="1.14.7", aws_provider_version="5.100.0",
        provider_lockfile_sha256="1" * 64, proposal_sha256="2" * 64, context_sha256="3" * 64,
        configuration_sha256="4" * 64, saved_plan_sha256="5" * 64, policy_sha256="6" * 64,
        manifest_sha256=manifest_sha256, manifest=manifest or {}, policy_version="v1",
        policy_verdict="REVIEW_REQUIRED", artifact_bucket="b", artifact_key=f"k-{key}",
        artifact_version_id="v", artifact_size_bytes=1, created_by_subject=founder().subject,
        created_at=datetime.now(UTC) - timedelta(days=1),
        expires_at=datetime.now(UTC) + expires_in,
    )
    db.add(artifact)
    db.flush()
    run.state = "PLAN_READY_REVIEW_ONLY"
    run.result_metadata = {"artifact_id": artifact.id}
    db.commit()
    return run, artifact


def _apply(db, project, revision, artifact, *, state, minutes, index):
    record = _apply_history_run(
        project_id=project.id, revision_id=revision.id,
        organization_id=founder().organization_id, requester_subject=founder().subject,
        created_at=datetime.now(UTC) + timedelta(minutes=minutes), index=index,
    )
    record.state = state
    if artifact is not None:
        record.artifact_id = artifact.id
    db.add(record)
    db.commit()
    return record


def test_an_expired_plan_is_planned_again_under_the_same_request():
    service, db, _, _ = service_with_dispatcher()
    _, _, revision = make_submitted_revision(service)
    run, _ = _ready_with_artifact(service, db, revision, "expired-key-000001", expires_in=-timedelta(hours=1))
    first_runner = run.runner_run_id

    replanned = service.replan_generated_plan_run(founder(), run.id, "replan-key-00000001")
    assert replanned["id"] == run.id
    assert replanned["state"] == "QUEUED"
    assert db.get(GeneratedPlanRun, run.id).runner_run_id != first_runner
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "generated_plan_run.replan_requested"))
    assert event.detail["reason"] == "PLAN_EXPIRED"
    # Replaying the same key does not start another attempt.
    assert service.replan_generated_plan_run(founder(), run.id, "replan-key-00000001")["id"] == run.id
    with pytest.raises(ValueError, match="only a ready plan"):
        service.replan_generated_plan_run(founder(), run.id, "replan-key-00000002")


def test_a_plan_whose_result_was_refused_can_be_planned_again():
    service, db, _, _ = service_with_dispatcher()
    _, _, revision = make_submitted_revision(service)
    view = service.request_generated_plan_run(founder(), revision.id, revision.content_digest, "refused-key-000001")
    run = db.get(GeneratedPlanRun, view["id"])
    first_runner = run.runner_run_id
    run.state, run.error_code = "RECONCILIATION_REQUIRED", "PLAN_RESULT_RECONCILIATION_REQUIRED"
    db.commit()

    replanned = service.replan_generated_plan_run(founder(), run.id, "replan-key-00000010")
    assert replanned["state"] == "QUEUED" and db.get(GeneratedPlanRun, run.id).runner_run_id != first_runner
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "generated_plan_run.replan_requested"))
    assert event.detail["reason"] == "PLAN_RESULT_REJECTED"

    # Other uncertain work is never planned over.
    run.state, run.error_code = "RECONCILIATION_REQUIRED", "BUILD_START_RECONCILIATION_REQUIRED"
    db.commit()
    with pytest.raises(ValueError, match="only a ready plan"):
        service.replan_generated_plan_run(founder(), run.id, "replan-key-00000011")


def test_a_plan_that_still_applies_is_not_planned_again():
    service, db, _, _ = service_with_dispatcher()
    _, _, revision = make_submitted_revision(service)
    run, _ = _ready_with_artifact(service, db, revision, "live-plan-key-0001", expires_in=timedelta(days=5))
    with pytest.raises(ValueError, match="still applies"):
        service.replan_generated_plan_run(founder(), run.id, "replan-key-00000003")
    with pytest.raises(ValueError, match="Idempotency-Key"):
        service.replan_generated_plan_run(founder(), run.id, "short")


@pytest.mark.parametrize("boundary,reason", [
    # The runner granted no apply scope: never approvable, so it may be planned again.
    ({"mode": "TENANT_ISOLATED_HTTP_STATE", "approval_allowed": False, "execution_allowed": False},
     "APPLY_SCOPE_UNAVAILABLE"),
    ({"mode": "TENANT_ISOLATED_HTTP_STATE", "approval_allowed": True, "execution_allowed": True}, None),
    # A first plan without remote state is blocked for another reason; planning again changes nothing.
    ({"mode": "INITIAL_PLAN_NO_REMOTE_STATE", "approval_allowed": False, "execution_allowed": False}, None),
])
def test_a_plan_granted_no_apply_scope_is_planned_again(boundary, reason):
    service, db, _, _ = service_with_dispatcher()
    _, _, revision = make_submitted_revision(service)
    run, _ = _ready_with_artifact(service, db, revision, "no-scope-key-00001", expires_in=timedelta(days=5),
                                  manifest={"planning_boundary": boundary})
    assert service._replan_reason(run) == reason
    if reason:
        service.replan_generated_plan_run(founder(), run.id, "replan-no-scope-00001")
        assert db.get(GeneratedPlanRun, run.id).state == "QUEUED"


@pytest.mark.parametrize("pricing,reason", [
    # Found live: a plan priced incomplete is never approvable, so it may be planned again.
    ({"status": "INCOMPLETE"}, "COST_EVIDENCE_INCOMPLETE"),
    ({"status": "COMPLETE"}, None),
    (None, None),
])
def test_a_plan_priced_incomplete_is_planned_again(pricing, reason):
    service, db, _, _ = service_with_dispatcher()
    _, _, revision = make_submitted_revision(service)
    manifest = {"planning_boundary": {"mode": "TENANT_ISOLATED_HTTP_STATE", "approval_allowed": True,
                                      "execution_allowed": True}}
    if pricing is not None:
        manifest["pricing_evidence"] = pricing
    run, _ = _ready_with_artifact(service, db, revision, "unpriced-key-00001", expires_in=timedelta(days=5),
                                  manifest=manifest)
    assert service._replan_reason(run) == reason


def test_a_deploy_is_planned_again_after_its_deployment_is_torn_down():
    service, db, _, _ = service_with_dispatcher()
    project, _, revision = make_submitted_revision(service)
    run, artifact = _ready_with_artifact(service, db, revision, "deploy-key-000001", expires_in=timedelta(days=5))
    _apply(db, project, revision, artifact, state="APPLIED_HEALTHY", minutes=-30, index=1)
    assert service._replan_reason(run) is None  # deployed and still standing

    teardown = _apply(db, project, revision, None, state="DESTROYED_VERIFIED", minutes=-5, index=2)
    assert service._replan_reason(run) == "DEPLOYMENT_TORN_DOWN"
    service.replan_generated_plan_run(founder(), run.id, "replan-key-00000004")
    assert db.get(GeneratedPlanRun, run.id).state == "QUEUED"

    # An unfinished teardown does not unlock a fresh deploy plan.
    teardown.state = "TEARDOWN_INCOMPLETE"
    db.commit()
    run.state = "PLAN_READY_REVIEW_ONLY"
    db.commit()
    assert service._replan_reason(run) is None


@pytest.mark.parametrize("mode", ["apply", "destroy"])
def test_a_plan_whose_own_apply_failed_is_planned_again_from_the_current_state(mode):
    service, db, _, _ = service_with_dispatcher()
    project, _, revision = make_submitted_revision(service)
    if mode == "destroy":  # a teardown plan follows a completed deploy
        _apply(db, project, revision, None, state="APPLIED_HEALTHY", minutes=-60, index=0)
    run, artifact = _ready_with_artifact(
        service, db, revision, f"failed-{mode}-key-01", expires_in=timedelta(days=5), mode=mode)
    failed = _apply(db, project, revision, artifact, state="RECONCILIATION_REQUIRED", minutes=-5, index=1)
    failed.error_code = "APPLY_BUILD_FAILED"
    db.commit()
    assert service._replan_reason(run) == "APPLY_FAILED"
    service.replan_generated_plan_run(founder(), run.id, f"replan-{mode}-failed-0001")
    assert db.get(GeneratedPlanRun, run.id).state == "QUEUED"
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "generated_plan_run.replan_requested"))
    assert event.detail["reason"] == "APPLY_FAILED"


@pytest.mark.parametrize("state,error", [
    ("BUILD_STARTED", None),  # still running
    ("RECONCILIATION_REQUIRED", "APPLY_BUILD_OUTCOME_UNCERTAIN"),  # retry the dispatch instead
    ("APPLIED_HEALTHY", None),
])
def test_a_plan_whose_apply_did_not_fail_for_good_is_not_planned_again(state, error):
    service, db, _, _ = service_with_dispatcher()
    project, _, revision = make_submitted_revision(service)
    run, artifact = _ready_with_artifact(service, db, revision, "not-failed-key-001", expires_in=timedelta(days=5))
    record = _apply(db, project, revision, artifact, state=state, minutes=-5, index=1)
    record.error_code = error
    db.commit()
    assert service._replan_reason(run) is None


def test_a_failed_apply_unlocks_its_plan_only_while_it_is_the_newest_apply():
    service, db, _, _ = service_with_dispatcher()
    project, _, revision = make_submitted_revision(service)
    run, artifact = _ready_with_artifact(service, db, revision, "older-fail-key-001", expires_in=timedelta(days=5))
    failed = _apply(db, project, revision, artifact, state="RECONCILIATION_REQUIRED", minutes=-30, index=1)
    failed.error_code = "APPLY_BUILD_FAILED"
    _apply(db, project, revision, None, state="APPLIED_HEALTHY", minutes=-5, index=2)
    assert service._replan_reason(run) is None


def test_a_teardown_plan_is_not_replanned_because_its_deployment_is_gone():
    service, db, _, _ = service_with_dispatcher()
    project, _, revision = make_submitted_revision(service)
    _apply(db, project, revision, None, state="APPLIED_HEALTHY", minutes=-60, index=1)
    run, artifact = _ready_with_artifact(
        service, db, revision, "destroy-key-00001", expires_in=timedelta(days=5), mode="destroy"
    )
    _apply(db, project, revision, artifact, state="DESTROYED_VERIFIED", minutes=-1, index=2)
    assert service._replan_reason(run) is None


def test_an_approved_plan_can_be_revised_and_keeps_governing_until_the_new_revision_is_approved():
    service, db, _, _ = service_with_dispatcher()
    project, _, revision = make_submitted_revision(service)
    service.decide_infrastructure_plan(
        workspace_admin(), revision.id, InfrastructurePlanDecision.APPROVED, revision.content_digest
    )
    deployed = _apply(db, project, revision, None, state="APPLIED_HEALTHY", minutes=-10, index=1)

    change = service.revise_infrastructure_plan_constraints(
        founder(), revision.infrastructure_plan_id, {"monthly_budget_usd": 250}
    )
    assert change.revision_number == revision.revision_number + 1
    assert revision_is_current(db, revision) and revision_is_current(db, change)

    # While the change waits, the live deployment can still be torn down.
    teardown = service.request_generated_plan_run(
        founder(), revision.id, revision.content_digest, "governing-key-0001", mode="destroy"
    )
    assert db.get(GeneratedPlanRun, teardown["id"]).request_document["destroys_apply_run_id"] == deployed.id

    service.submit_infrastructure_plan(founder(), change.id)
    service.decide_infrastructure_plan(
        workspace_admin(), change.id, InfrastructurePlanDecision.APPROVED, change.content_digest
    )
    db.refresh(revision)
    assert not revision_is_current(db, revision)
    with pytest.raises(ValueError, match="stale"):
        service.request_generated_plan_run(
            founder(), revision.id, revision.content_digest, "governing-key-0002", mode="destroy"
        )
    # The approved change updates the same deployment, so its teardown reverses it.
    update_teardown = service.request_generated_plan_run(
        founder(), change.id, change.content_digest, "governing-key-0003", mode="destroy"
    )
    assert (
        db.get(GeneratedPlanRun, update_teardown["id"]).request_document["destroys_apply_run_id"]
        == deployed.id
    )


def test_a_submitted_revision_still_cannot_be_revised():
    service, _, _, _ = service_with_dispatcher()
    _, _, revision = make_submitted_revision(service)
    with pytest.raises(ValueError, match="draft, rejected or approved"):
        service.revise_infrastructure_plan_constraints(
            founder(), revision.infrastructure_plan_id, {"monthly_budget_usd": 250}
        )


def test_api_credentials_are_listed_without_secrets_and_show_revocation():
    service, _, _, _ = service_with_dispatcher()
    created = service.create_api_credential(workspace_admin(), "CI", ["read"])
    kept = service.create_api_credential(workspace_admin(), "Deploys", ["read", "plans:write"])
    service.revoke_api_credential(workspace_admin(), created["id"])
    listed = {item["id"]: item for item in service.api_credentials(workspace_admin())}
    assert set(listed) >= {created["id"], kept["id"]}
    assert listed[created["id"]]["revoked_at"] is not None
    assert listed[kept["id"]] == {
        "id": kept["id"], "name": "Deploys", "scopes": ["plans:write", "read"],
        "created_at": listed[kept["id"]]["created_at"], "revoked_at": None,
    }
    assert all("token" not in item and "token_digest" not in item for item in listed.values())
    with pytest.raises(PermissionError):
        service.api_credentials(founder())


def test_revision_view_says_which_revision_governs_the_deployment():
    service, _, _, _ = service_with_dispatcher()
    _, _, revision = make_submitted_revision(service)
    service.decide_infrastructure_plan(
        workspace_admin(), revision.id, InfrastructurePlanDecision.APPROVED, revision.content_digest
    )
    change = service.revise_infrastructure_plan_constraints(
        founder(), revision.infrastructure_plan_id, {"monthly_budget_usd": 250}
    )
    approved_view = service.infrastructure_plan_revision_detail(founder(), revision.id)
    assert approved_view["governs_deployment"] is True
    assert [item["id"] for item in approved_view["plan_revisions"]] == [change.id, revision.id]
    assert approved_view["plan_revisions"][0]["state"] == "DRAFT"
    service.submit_infrastructure_plan(founder(), change.id)
    service.decide_infrastructure_plan(
        workspace_admin(), change.id, InfrastructurePlanDecision.APPROVED, change.content_digest
    )
    assert service.infrastructure_plan_revision_detail(founder(), revision.id)["governs_deployment"] is False
    assert service.infrastructure_plan_revision_detail(founder(), change.id)["governs_deployment"] is True


def test_an_apply_run_can_record_a_retried_or_replanned_runner_id():
    """After a retry or re-plan the saved plan is named by a runner id, not the request id.

    PostgreSQL enforced a foreign key from the apply run to the plan request
    id, so applying such a plan failed with a server error. The column is a
    plain runner id now; readers resolve it by request id or runner id.
    """
    from davdeploy.models import GeneratedPlanApplyRun as ApplyRun

    column = ApplyRun.__table__.c.source_plan_run_id
    assert not column.foreign_keys


def test_a_plan_bound_to_older_permissions_is_planned_again_as_a_fresh_request():
    from davdeploy.generated_plan_artifacts import canonical_json_digest

    service, db, _, _ = service_with_dispatcher()
    project, _, revision = make_submitted_revision(service)
    _apply(db, project, revision, None, state="APPLIED_HEALTHY", minutes=-60, index=1)
    run, _ = _ready_with_artifact(
        service, db, revision, "stale-destroy-0001", expires_in=timedelta(days=5), mode="destroy"
    )
    document = dict(run.request_document)
    document["apply_access_policy_version"] = "nova-apply-plan-scope.v1"
    run.request_document = document
    run.request_sha256 = canonical_json_digest(document)
    db.commit()

    view = service.replan_generated_plan_run(founder(), run.id, "stale-replan-key-0001")
    fresh = db.get(GeneratedPlanRun, view["id"])
    assert fresh.id != run.id and fresh.state == "QUEUED"
    assert fresh.request_document["plan_mode"] == "destroy"
    assert not service._binds_older_permissions(fresh)


def test_a_failed_plan_is_planned_again_by_the_same_request_or_a_replan():
    """A hosted teardown plan failed on a since-fixed role; the same request kept returning the failed run."""
    service, db, _, _ = service_with_dispatcher()
    _, _, revision = make_submitted_revision(service)
    view = service.request_generated_plan_run(founder(), revision.id, revision.content_digest, "failed-key-0000001")
    run = db.get(GeneratedPlanRun, view["id"])
    first_runner = run.runner_run_id
    run.state, run.error_code = "FAILED", "CODEBUILD_FAILED"
    db.commit()

    again = service.request_generated_plan_run(founder(), revision.id, revision.content_digest, "failed-key-0000002")
    assert again["id"] == run.id and again["state"] == "QUEUED"
    assert db.get(GeneratedPlanRun, run.id).runner_run_id != first_runner
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "generated_plan_run.replan_requested"))
    assert event.detail["reason"] == "PLAN_FAILED"

    run.state, run.error_code = "FAILED", "CODEBUILD_FAILED"
    db.commit()
    replanned = service.replan_generated_plan_run(founder(), run.id, "replan-key-00000020")
    assert replanned["state"] == "QUEUED"
    # A run that has not failed is returned as it is.
    assert service.request_generated_plan_run(
        founder(), revision.id, revision.content_digest, "failed-key-0000003")["state"] == "QUEUED"


def test_asking_to_deploy_again_after_a_teardown_plans_the_account_again():
    service, db, _, _ = service_with_dispatcher()
    project, _, revision = make_submitted_revision(service)
    run, artifact = _ready_with_artifact(service, db, revision, "deploy-key-000101", expires_in=timedelta(days=5))
    _apply(db, project, revision, artifact, state="APPLIED_HEALTHY", minutes=-30, index=1)
    # While the deployment stands, the same request returns the same ready plan.
    again = service.request_generated_plan_run(founder(), revision.id, revision.content_digest, "deploy-key-000102")
    assert again["id"] == run.id and again["state"] == "PLAN_READY_REVIEW_ONLY"

    _apply(db, project, revision, None, state="DESTROYED_VERIFIED", minutes=-5, index=2)
    first_runner = run.runner_run_id
    redeploy = service.request_generated_plan_run(
        founder(), revision.id, revision.content_digest, "deploy-key-000103")
    assert redeploy["id"] == run.id and redeploy["state"] == "QUEUED"
    assert db.get(GeneratedPlanRun, run.id).runner_run_id != first_runner
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "generated_plan_run.replan_requested"))
    assert event.detail["reason"] == "DEPLOYMENT_TORN_DOWN"


def test_a_replan_after_the_settings_change_binds_the_new_settings():
    """Found live: a health check path set after the plan request never reached the replanned plan."""
    service, db, _, _ = service_with_dispatcher()
    project, _, revision = make_submitted_revision(service)
    run, _ = _ready_with_artifact(service, db, revision, "settings-plan-0001", expires_in=timedelta(days=5),
                                  manifest={"pricing_evidence": {"status": "INCOMPLETE"}})
    assert not service._binds_older_settings(run)
    service.set_app_health_path(workspace_admin(), project.id, "/home")
    assert service._binds_older_settings(run)

    view = service.replan_generated_plan_run(founder(), run.id, "settings-replan-0001")
    fresh = db.get(GeneratedPlanRun, view["id"])
    assert fresh.id != run.id and fresh.state == "QUEUED"
    assert fresh.request_document["app_settings"]["health_path"] == "/home"
    assert not service._binds_older_settings(fresh)


def test_a_failed_deploy_then_a_failed_teardown_leave_both_plans_to_be_made_again():
    """Found live: a deploy over resources no state recorded failed, then its teardown's result
    could not be verified. Neither plan could be made again, so the project was stuck."""
    service, db, _, _ = service_with_dispatcher()
    project, _, revision = make_submitted_revision(service)
    deploy, deploy_artifact = _ready_with_artifact(service, db, revision, "stuck-deploy-key-01",
                                                   expires_in=timedelta(days=5))
    failed = _apply(db, project, revision, deploy_artifact, state="RECONCILIATION_REQUIRED", minutes=-20, index=1)
    failed.error_code = "APPLY_BUILD_FAILED"
    teardown, teardown_artifact = _ready_with_artifact(service, db, revision, "stuck-teardown-key-1",
                                                       expires_in=timedelta(days=5), mode="destroy",
                                                       manifest_sha256="8" * 64)
    unverified = _apply(db, project, revision, teardown_artifact, state="RECONCILIATION_REQUIRED", minutes=-5, index=2)
    unverified.error_code = "APPLY_RESULT_NOT_VERIFIED"
    db.commit()
    assert service._replan_reason(deploy) == "APPLY_FAILED"
    assert service._replan_reason(teardown) == "APPLY_FAILED"
    service.replan_generated_plan_run(founder(), deploy.id, "replan-stuck-deploy-01")
    assert db.get(GeneratedPlanRun, deploy.id).state == "QUEUED"


def test_a_failed_apply_does_not_unlock_its_plan_while_a_later_operation_is_uncertain():
    service, db, _, _ = service_with_dispatcher()
    project, _, revision = make_submitted_revision(service)
    run, artifact = _ready_with_artifact(service, db, revision, "uncertain-key-00001", expires_in=timedelta(days=5))
    failed = _apply(db, project, revision, artifact, state="RECONCILIATION_REQUIRED", minutes=-30, index=1)
    failed.error_code = "APPLY_BUILD_FAILED"
    later = _apply(db, project, revision, None, state="RECONCILIATION_REQUIRED", minutes=-5, index=2)
    later.error_code = "APPLY_BUILD_OUTCOME_UNCERTAIN"
    db.commit()
    assert service._replan_reason(run) is None
