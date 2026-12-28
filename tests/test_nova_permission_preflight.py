"""Permission preflight: the customer sees every gap before approval, not mid-apply."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from davdeploy.models import (
    Base,
    CloudConnection,
    GeneratedPlanArtifact,
    GeneratedPlanPermissionPreflight,
    InfrastructurePlan,
    InfrastructurePlanRevision,
    Organization,
    Project,
)
from davdeploy.nova_apply_access import (
    NOVA_APPLY_ACCESS_POLICY_VERSION,
    NOVA_APPLY_ROLE_PROFILE_VERSION,
    BlueprintApplyScope,
    blueprint_apply_access_policy,
)
from davdeploy.nova_apply_role_profile import (
    NovaApplyPermissionGapError,
    NovaApplyRoleOutdatedError,
    NovaApplyRoleProfile,
)
from davdeploy.policy import PolicyClient
from davdeploy.security import Principal
from davdeploy.service import ProductService
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from test_product import LocalExecutor

ORG = "0b5f1c55-8d9f-4f53-9d43-3f4d4f6b8a11"
PROJECT = "1c6a2d66-9eaf-4064-8e54-4a5e5a7c9b22"
CONNECTION = "3964addb-9f00-4c87-b829-2c3cd3b0b48c"
ACCOUNT = "654654474502"
ARTIFACT = "94d46479-0000-4000-8000-000000000001"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-{CONNECTION}"
ADMIN = Principal("admin", ORG, "administrator")


class Secrets:
    def get_external_id(self, reference):
        assert reference == "secret-ref"
        return "external-id"


class Verifier:
    def __init__(self, outcome):
        self.outcome = outcome
        self.calls = []

    def verify_apply_role(self, connection_id, role_arn, external_id, region, session_policy):
        self.calls.append((connection_id, role_arn, region, session_policy))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return NovaApplyRoleProfile(ACCOUNT, ROLE, NOVA_APPLY_ROLE_PROFILE_VERSION, "a" * 64, 113)


@pytest.fixture
def service():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = Session(engine, expire_on_commit=False)
    scope = blueprint_apply_access_policy(
        account_id=ACCOUNT, region="us-east-1",
        scope=BlueprintApplyScope(name_suffix="dff5f13fda1c4e6f9c68", project_tag="sha256:" + "a" * 64),
    )
    db.add_all([
        Organization(id=ORG, name="preflight-org"),
        Project(id=PROJECT, organization_id=ORG, name="preflight-project"),
        CloudConnection(id=CONNECTION, organization_id=ORG, provider="aws", display_name="acct",
                        account_id=ACCOUNT, external_id_secret_ref="secret-ref", setup_state="VERIFIED"),
        InfrastructurePlan(id="plan-1", organization_id=ORG, project_id=PROJECT, creator_subject="admin",
                           title="Preflight"),
        InfrastructurePlanRevision(id="revision-1", infrastructure_plan_id="plan-1", organization_id=ORG,
                                   revision_number=1, state="APPROVED", content_digest="d" * 64,
                                   content={"target": {"connection_id": CONNECTION, "account_id": ACCOUNT,
                                                       "region": "us-east-1"}}),
        GeneratedPlanArtifact(
            id=ARTIFACT, organization_id=ORG, project_id=PROJECT, revision_id="revision-1", run_id="run-1",
            target_account_id=ACCOUNT, region="us-east-1", terraform_version="1.14.7",
            aws_provider_version="5.100.0", provider_lockfile_sha256="1" * 64, proposal_sha256="2" * 64,
            context_sha256="3" * 64, configuration_sha256="4" * 64, saved_plan_sha256="5" * 64,
            policy_sha256="6" * 64, manifest_sha256="7" * 64,
            manifest={"customer_apply_access": {"status": "READY", "version": scope.version,
                                                "session_policy_sha256": scope.sha256,
                                                "session_policy": scope.document}},
            policy_version="v1", policy_verdict="REVIEW_REQUIRED", artifact_bucket="b", artifact_key="k",
            artifact_version_id="v", artifact_size_bytes=1, created_by_subject="admin",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        ),
    ])
    db.commit()
    yield ProductService(db, policy=PolicyClient(fixture=True), executor=LocalExecutor(), connection_secrets=Secrets())
    db.close()
    engine.dispose()


def _artifact(service):
    return service.db.get(GeneratedPlanArtifact, ARTIFACT)


def test_an_applicable_plan_needs_a_preflight_before_approval(service):
    view = service._permission_preflight_view(_artifact(service))
    assert view["status"] == "REQUIRED"
    assert view["blocker"] == "PERMISSION_PREFLIGHT_REQUIRED"
    detail = service.generated_plan_artifact_detail(ADMIN, ARTIFACT)
    assert "PERMISSION_PREFLIGHT_REQUIRED" in detail["approval_blockers"]
    assert detail["approval_allowed"] is False


def test_preflight_checks_the_exact_session_policy_and_passes(service):
    verifier = Verifier(None)
    result = service.run_generated_plan_permission_preflight(ADMIN, ARTIFACT, verifier=verifier)
    assert result["status"] == "PASSED" and result["blocker"] is None
    ((connection, role, region, policy),) = verifier.calls
    assert (connection, role, region) == (CONNECTION, ROLE, "us-east-1")
    assert policy == _artifact(service).manifest["customer_apply_access"]["session_policy"]
    detail = service.generated_plan_artifact_detail(ADMIN, ARTIFACT)
    assert "PERMISSION_PREFLIGHT_REQUIRED" not in detail["approval_blockers"]
    assert detail["permission_preflight"]["status"] == "PASSED"


def test_preflight_reports_every_missing_permission_at_once(service):
    gaps = [
        {"action": "apigateway:TagResource", "resource": "arn:aws:apigateway:us-east-1::/apis/p/stages",
         "decision": "explicitDeny"},
        {"action": "kms:DescribeKey", "resource": f"arn:aws:kms:us-east-1:{ACCOUNT}:key/p",
         "decision": "implicitDeny"},
    ]
    result = service.run_generated_plan_permission_preflight(
        ADMIN, ARTIFACT, verifier=Verifier(NovaApplyPermissionGapError("gap", missing=gaps)))
    assert result["status"] == "PERMISSION_GAP"
    assert result["blocker"] == "PERMISSION_PREFLIGHT_FAILED"
    assert result["missing_permissions"] == gaps


def test_an_outdated_role_is_one_stack_update(service, monkeypatch):
    monkeypatch.setenv("DAVDEPLOY_NOVA_APPLY_ROLE_TEMPLATE_URL", "https://templates.example/role-v5.yaml")
    result = service.run_generated_plan_permission_preflight(
        ADMIN, ARTIFACT,
        verifier=Verifier(NovaApplyRoleOutdatedError("old", missing_actions=["apigateway:TagResource"])))
    assert result["status"] == "ROLE_UPDATE_REQUIRED"
    assert result["blocker"] == "ROLE_UPDATE_REQUIRED"
    assert result["missing_role_actions"] == ["apigateway:TagResource"]
    assert result["role_update"] == {
        "template_url": "https://templates.example/role-v5.yaml",
        "stack_name": f"davdeploy-NovaApply-{CONNECTION}",
        "parameters": {},
    }


def test_a_one_link_connection_updates_its_parent_stack(service, monkeypatch):
    """The deploy role is nested in the connect stack: that one stack is what the customer updates."""
    from davdeploy.models import CloudConnection

    monkeypatch.setenv("DAVDEPLOY_NOVA_APPLY_ROLE_TEMPLATE_URL", "https://templates.example/role-v5.yaml")
    monkeypatch.setenv("DAVDEPLOY_AWS_CONNECT_TEMPLATE_URL", "https://templates.example/connect-v2.yaml")
    service.db.get(CloudConnection, CONNECTION).connection_mode = "byoc_one_stack"
    service.db.commit()
    result = service.run_generated_plan_permission_preflight(
        ADMIN, ARTIFACT, verifier=Verifier(NovaApplyRoleOutdatedError("old", missing_actions=[])))
    assert result["role_update"] == {
        "stack_name": f"davdeploy-Connect-{CONNECTION}",
        "template_url": "https://templates.example/connect-v2.yaml",
        "parameters": {"ApplyTemplateUrl": "https://templates.example/role-v5.yaml"},
    }


def test_aws_failures_are_recorded_not_raised(service):
    result = service.run_generated_plan_permission_preflight(
        ADMIN, ARTIFACT, verifier=Verifier(RuntimeError("sts down")))
    assert result["status"] == "UNVERIFIABLE"
    assert result["blocker"] == "PERMISSION_PREFLIGHT_FAILED"
    assert "sts down" not in (result["detail"] or "")


def test_a_pass_expires_and_does_not_carry_across_scope_versions(service, monkeypatch):
    service.run_generated_plan_permission_preflight(ADMIN, ARTIFACT, verifier=Verifier(None))
    record = service.db.scalar(select(GeneratedPlanPermissionPreflight))
    record.checked_at = datetime.now(UTC) - timedelta(hours=25)
    service.db.commit()
    assert service._permission_preflight_view(_artifact(service))["status"] == "REQUIRED"

    record.checked_at = datetime.now(UTC)
    service.db.commit()
    import davdeploy.service as service_module

    monkeypatch.setattr(service_module, "NOVA_APPLY_ROLE_PROFILE_VERSION", "nova-apply-role-profile.v1399")
    assert service._permission_preflight_view(_artifact(service))["status"] == "REQUIRED"
    assert NOVA_APPLY_ACCESS_POLICY_VERSION  # the view keys on both versions


def test_plans_without_an_apply_scope_are_not_gated(service):
    source = _artifact(service)
    columns = {c.name: getattr(source, c.name) for c in GeneratedPlanArtifact.__table__.columns}
    plain = GeneratedPlanArtifact(**{**columns, "id": "plain-artifact", "manifest": {}, "manifest_sha256": "8" * 64, "artifact_key": "k-plain", "run_id": "run-plain", "created_at": None})
    service.db.add(plain)
    service.db.commit()
    assert service._permission_preflight_view(plain) is None
    with pytest.raises(ValueError, match="no customer apply scope"):
        service.run_generated_plan_permission_preflight(ADMIN, "plain-artifact", verifier=Verifier(None))


def test_preflight_runs_automatically_when_a_plan_becomes_ready(service, monkeypatch):
    calls = []
    monkeypatch.setattr(service, "run_generated_plan_permission_preflight",
                        lambda principal, artifact_id: calls.append((principal.subject, artifact_id)))
    service._auto_permission_preflight(ORG, ARTIFACT)
    assert calls == []  # only when exact-plan apply is enabled
    monkeypatch.setenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY", "true")
    service._auto_permission_preflight(ORG, ARTIFACT)
    assert calls == [("system-nova-plan-worker", ARTIFACT)]


def test_an_automatic_preflight_failure_never_breaks_plan_reconciliation(service, monkeypatch):
    monkeypatch.setenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY", "true")

    def boom(principal, artifact_id):
        raise RuntimeError("secrets unavailable")

    monkeypatch.setattr(service, "run_generated_plan_permission_preflight", boom)
    service._auto_permission_preflight(ORG, ARTIFACT)  # does not raise
    assert service._permission_preflight_view(_artifact(service))["status"] == "REQUIRED"


def _records(service):
    return service.db.scalars(select(GeneratedPlanPermissionPreflight)).all()


def test_a_customer_check_is_queued_for_the_worker_and_returns_at_once(service, monkeypatch):
    monkeypatch.setenv("DAVDEPLOY_WORKER_QUEUE_URL", "https://sqs.example/queue")
    woken = []
    monkeypatch.setattr(service, "_wake_worker", lambda kind, job_id: woken.append((kind, job_id)))
    queued = service.queue_generated_plan_permission_preflight(ADMIN, ARTIFACT)
    assert queued["status"] == "QUEUED" and queued["blocker"] == "PERMISSION_PREFLIGHT_RUNNING"
    assert woken == [("permission_preflight", _records(service)[0].id)]
    # Approval waits for the result, and asking again does not queue a second check.
    assert "PERMISSION_PREFLIGHT_RUNNING" in service.generated_plan_artifact_detail(ADMIN, ARTIFACT)["approval_blockers"]
    assert service.queue_generated_plan_permission_preflight(ADMIN, ARTIFACT)["status"] == "QUEUED"
    assert len(_records(service)) == 1

    verifier = Verifier(None)
    assert service.run_next_permission_preflight(verifier=verifier) is True
    assert len(verifier.calls) == 1
    assert service.permission_preflight_status(ADMIN, ARTIFACT)["status"] == "PASSED"
    assert service.run_next_permission_preflight(verifier=verifier) is False


def test_the_worker_records_every_gap_it_finds(service, monkeypatch):
    monkeypatch.setenv("DAVDEPLOY_WORKER_QUEUE_URL", "https://sqs.example/queue")
    monkeypatch.setattr(service, "_wake_worker", lambda *_: None)
    service.queue_generated_plan_permission_preflight(ADMIN, ARTIFACT)
    gaps = [{"action": "ecs:CreateService", "resource": "*", "decision": "implicitDeny"}]
    service.run_next_permission_preflight(verifier=Verifier(NovaApplyPermissionGapError("gap", missing=gaps)))
    status = service.permission_preflight_status(ADMIN, ARTIFACT)
    assert status["status"] == "PERMISSION_GAP" and status["missing_permissions"] == gaps


def test_without_a_worker_queue_the_check_runs_before_returning(service, monkeypatch):
    monkeypatch.delenv("DAVDEPLOY_WORKER_QUEUE_URL", raising=False)
    monkeypatch.setattr("davdeploy.service.StsAwsDiscovery", lambda: Verifier(None))
    assert service.queue_generated_plan_permission_preflight(ADMIN, ARTIFACT)["status"] == "PASSED"


def test_a_check_lost_with_its_worker_can_be_run_again(service, monkeypatch):
    monkeypatch.setenv("DAVDEPLOY_WORKER_QUEUE_URL", "https://sqs.example/queue")
    monkeypatch.setattr(service, "_wake_worker", lambda *_: (_ for _ in ()).throw(RuntimeError("no queue")))
    # A failed wake-up still leaves the check queued for the next one.
    assert service.queue_generated_plan_permission_preflight(ADMIN, ARTIFACT)["status"] == "QUEUED"
    (record,) = _records(service)
    record.status, record.checked_at = "RUNNING", datetime.now(UTC) - timedelta(minutes=11)
    service.db.commit()
    stalled = service.permission_preflight_status(ADMIN, ARTIFACT)
    assert stalled["status"] == "UNVERIFIABLE" and "did not finish" in stalled["detail"]
    assert service.queue_generated_plan_permission_preflight(ADMIN, ARTIFACT)["status"] == "QUEUED"
    assert len(_records(service)) == 2


def test_a_scope_that_changed_after_queueing_is_not_checked(service, monkeypatch):
    monkeypatch.setenv("DAVDEPLOY_WORKER_QUEUE_URL", "https://sqs.example/queue")
    monkeypatch.setattr(service, "_wake_worker", lambda *_: None)
    service.queue_generated_plan_permission_preflight(ADMIN, ARTIFACT)
    (record,) = _records(service)
    record.session_policy_sha256 = "0" * 64
    service.db.commit()
    verifier = Verifier(None)
    service.run_next_permission_preflight(verifier=verifier)
    assert verifier.calls == []
    assert service.db.get(GeneratedPlanPermissionPreflight, record.id).status == "UNVERIFIABLE"


def test_the_api_starts_the_check_and_reads_it_back():
    from davdeploy.main import app

    routes = {(route.path, method) for route in app.routes for method in getattr(route, "methods", ())}
    path = "/api/v1/generated-plan-artifacts/{artifact_id}/permission-preflight"
    assert (path, "POST") in routes and (path, "GET") in routes
