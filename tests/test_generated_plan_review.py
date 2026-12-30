from __future__ import annotations

import hashlib
import json
import os
import uuid
from pathlib import Path
from types import SimpleNamespace

import davdeploy.service as service_module
import pytest
from davdeploy.db import make_engine, run_migrations
from davdeploy.domain import InfrastructurePlanDecision
from davdeploy.generated_deployment_contract import (
    GeneratedDeploymentProposal,
    GeneratedResource,
    WorkloadRequirements,
)
from davdeploy.generated_plan_artifacts import StoredPlanObject, canonical_json_digest
from davdeploy.generated_plan_inspection import TerraformPlanSummary
from davdeploy.generated_plan_ownership import PlanOwnershipScope
from davdeploy.generated_plan_policy import (
    GeneratedPlanPolicyResult,
    PlanPolicyFinding,
    PlanPolicyVerdict,
)
from davdeploy.generated_plan_pricing import (
    TrustedPlanPricingContext,
    evaluate_generated_plan_pricing,
)
from davdeploy.generated_terraform_plan import GeneratedTerraformPlan
from davdeploy.main import app, product_service
from davdeploy.models import (
    DataLifecycleRequest,
    GeneratedPlanApplyRun,
    GeneratedPlanApproval,
    GeneratedPlanArtifact,
)
from davdeploy.policy import PolicyClient
from davdeploy.security import Principal, issue_local_token
from davdeploy.service import ProductService, plan_hash
from davdeploy.terraform_generation import generation_context_digest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from test_customer_plan_review import complete_prompt
from test_product import LocalExecutor, founder, make_service, operator

ACCOUNT_ID = "654654474502"
PLAN_BYTES = b"opaque saved plan bytes"
RUN_ID = str(uuid.uuid4())


def administrator():
    return Principal("user-administrator", "org-demo", "administrator")


class ArtifactStoreFixture:
    def __init__(self, *, missing_on_verify: bool = False):
        self.missing_on_verify = missing_on_verify
        self.saved = []
        self.verified = []

    def store_saved_plan(self, path, **kwargs):
        assert Path(path).read_bytes() == PLAN_BYTES
        self.saved.append(kwargs)
        return StoredPlanObject(
            "davdeploy-tfplans-654654474502",
            "plans/nova-generated/org-hash/project-hash/revision-hash/run/plan.tfplan",
            "version-exact-1",
            len(PLAN_BYTES),
            hashlib.sha256(PLAN_BYTES).hexdigest(),
        )

    def verify_stored_plan(self, stored, *, run_id, **_scope):
        self.verified.append((stored, run_id))
        if self.missing_on_verify:
            from davdeploy.generated_plan_artifacts import GeneratedPlanArtifactError

            raise GeneratedPlanArtifactError("not found")

    def store_execution_workspace(self, path, **kwargs):
        payload = Path(path).read_bytes()
        self.workspace = payload
        return StoredPlanObject(
            "davdeploy-tfplans-654654474502",
            "plans/nova-generated/org-hash/project-hash/revision-hash/run/workspace.tar.gz",
            "workspace-version-exact-1",
            len(payload),
            hashlib.sha256(payload).hexdigest(),
        )

    def verify_execution_workspace(self, stored, *, run_id, **_scope):
        self.verified.append((stored, run_id))
        if self.missing_on_verify:
            from davdeploy.generated_plan_artifacts import GeneratedPlanArtifactError

            raise GeneratedPlanArtifactError("not found")


def make_submitted_revision(
    service, *, usage_assumptions=None, additional_pricing_assumptions=None
):
    project = service.create_project(
        founder(), "nova-artifact-project", "https://github.com/example/nova-artifact", "main"
    )
    connection = service.create_cloud_connection(
        founder(), "Verified test account", "aws", "byoc_role_contract"
    )
    connection.account_id = ACCOUNT_ID
    connection.setup_state = "VERIFIED"
    connection.plan_role_arn = f"arn:aws:iam::{ACCOUNT_ID}:role/davdeployPlan-{connection.id}"
    connection.plan_role_setup_state = "PROFILE_VERIFIED"
    connection.external_id_secret_ref = service.connection_secrets.put_external_id(
        founder().organization_id, connection.id, "fixture-nova-plan-external-id"
    )
    service.db.commit()
    snapshot = service.cloud_discovery.inventory("local-aws-fixture", "us-east-1")
    service.record_cloud_inventory_snapshot(
        founder(),
        connection.id,
        "us-east-1",
        snapshot.provenance,
        snapshot.discovered_at,
        snapshot.model_dump(mode="json"),
    )
    intent = service.create_intent(
        founder(),
        project.id,
        complete_prompt(500),
        project.repository_url,
        connection.id,
        "nova-generated-artifact-intent",
    )
    deployment = service.plan_intent(founder(), intent.id)
    revision = service.create_customer_plan_review(founder(), deployment.id)
    revision.content["target"]["account_id"] = ACCOUNT_ID
    revision.content["target"]["region"] = "us-east-1"
    if usage_assumptions is not None:
        revision.content.setdefault("application_analysis", {}).setdefault(
            "workload_spec", {}
        )["pricing_usage_assumptions"] = usage_assumptions
    if additional_pricing_assumptions is not None:
        revision.content.setdefault("application_analysis", {}).setdefault(
            "workload_spec", {}
        ).update(additional_pricing_assumptions)
    revision.content_digest = plan_hash(revision.content)
    service.db.commit()
    service.submit_infrastructure_plan(founder(), revision.id)
    return project, connection, revision


def make_approved_revision(service):
    project, connection, revision = make_submitted_revision(service)
    approved = service.decide_infrastructure_plan(
        operator(), revision.id, InfrastructurePlanDecision.APPROVED, revision.content_digest
    )
    return project, connection, approved


def generated_runner_result(
    tmp_path, revision, project, *, rationale="Private application storage."
):
    plan_file = tmp_path / "saved.tfplan"
    plan_file.write_bytes(PLAN_BYTES)
    os.chmod(plan_file, 0o600)
    workspace_bundle = tmp_path / "execution-workspace.tar.gz"
    workspace_bundle.write_bytes(b"exact plan-time workspace")
    os.chmod(workspace_bundle, 0o600)
    proposal = GeneratedDeploymentProposal(
        contract_version="1.1",
        source_revision=revision.id,
        context_digest=generation_context_digest(revision.content, revision.id),
        resources=(
            GeneratedResource(
                resource_id="app-storage",
                resource_type="aws_s3_bucket",
                name="app_data",
                arguments={"bucket": "private-test-data"},
                rationale=rationale,
            ),
        ),
        requirements=WorkloadRequirements(region="us-east-1"),
    )
    proposal_digest = canonical_json_digest(proposal.model_dump(mode="json"))
    pricing_context = TrustedPlanPricingContext.from_persisted_revision(
        revision.content, expected_sha256=revision.content_digest
    )
    pricing = evaluate_generated_plan_pricing(
        {
            "format_version": "1.2",
            "applyable": True,
            "errored": False,
            "configuration": {
                "provider_config": {
                    "aws": {"expressions": {"region": {"constant_value": "us-east-1"}}}
                }
            },
            "planned_values": {
                "root_module": {
                    "resources": [
                        {
                            "address": "aws_s3_bucket.app_data",
                            "mode": "managed",
                            "type": "aws_s3_bucket",
                            "values": {"bucket": "private-test-data"},
                        }
                    ]
                }
            },
            "resource_changes": [
                {
                    "address": "aws_s3_bucket.app_data",
                    "type": "aws_s3_bucket",
                    "change": {
                        "actions": ["create"],
                        "after": {"bucket": "private-test-data"},
                    },
                }
            ],
        },
        trusted_context=pricing_context,
        proposal_declared_budget_minor=proposal.requirements.monthly_budget_minor,
        proposal_declared_currency=proposal.requirements.currency,
    )
    policy = GeneratedPlanPolicyResult(
        PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW, "generated-plan-policy-test", ()
    )
    summary = TerraformPlanSummary(
        format_version="1.2",
        applyable=True,
        errored=False,
        resource_changes=(),
        create_count=1,
        update_count=0,
        delete_count=0,
        replacement_count=0,
        read_count=0,
        no_op_count=0,
        drift_count=0,
        contains_sensitive_changes=False,
    )
    ownership_scope = PlanOwnershipScope(
        organization_id=founder().organization_id,
        workspace_id=founder().organization_id,
        project_id=project.id,
        plan_id=revision.infrastructure_plan_id,
        revision_id=revision.id,
        environment_id=(revision.content.get("target") or {}).get("environment_id"),
    )
    generated = GeneratedTerraformPlan(
        summary=summary,
        policy=policy,
        pricing=pricing,
        target_account_id=ACCOUNT_ID,
        region="us-east-1",
        terraform_version="1.14.7",
        aws_provider_version="5.100.0",
        provider_lockfile_sha256="b" * 64,
        provider_schema_format_version="1.0",
        provider_schema_sha256="8" * 64,
        proposal_sha256=proposal_digest,
        context_sha256=proposal.context_digest,
        configuration_sha256="c" * 64,
        ownership_scope_sha256=ownership_scope.scope_sha256(),
        ownership_plan_id_sha256=ownership_scope.plan_id_sha256(),
        saved_plan_sha256=hashlib.sha256(PLAN_BYTES).hexdigest(),
        saved_plan_path=str(plan_file),
        workspace_bundle_sha256=hashlib.sha256(workspace_bundle.read_bytes()).hexdigest(),
        workspace_bundle_path=str(workspace_bundle),
    )
    return proposal, generated


def service_with_artifact_store(store):
    service, db = make_service()
    service.generated_plan_artifact_store = store
    return service, db


def service_with_file_database(store, database_path):
    engine = make_engine(f"sqlite+pysqlite:///{database_path}")
    run_migrations(engine)
    db = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)()
    service = ProductService(
        db,
        policy=PolicyClient(fixture=True),
        executor=LocalExecutor(),
        generated_plan_artifact_store=store,
    )
    service.seed_local_identity()
    return service, db


def test_submitted_generated_plan_persists_and_waits_for_cost_evidence(tmp_path):
    store = ArtifactStoreFixture()
    service, db = service_with_artifact_store(store)
    project, _, revision = make_submitted_revision(service)
    proposal, generated = generated_runner_result(
        tmp_path, revision, project, rationale="Stockage privé sécurisé."
    )

    artifact = service.persist_generated_plan_artifact(
        founder(), revision.id, RUN_ID, proposal, generated
    )
    detail = service.generated_plan_artifact_detail(founder(), artifact.id)
    with pytest.raises(PermissionError, match="not found in this organization"):
        service.generated_plan_artifact_detail(
            Principal("foreign-tenant", "org-foreign", "administrator"), artifact.id
        )

    assert detail["state"] == "BLOCKED_NO_REMOTE_STATE"
    assert detail["pricing"]["status"] == "INCOMPLETE"
    assert detail["pricing"]["region"] == "us-east-1"
    assert detail["pricing"]["currency"] == "USD"
    assert detail["pricing"]["monthly_low_minor"] is None
    assert detail["pricing"]["monthly_high_minor"] is None
    assert detail["pricing"]["monthly_budget_minor"] == 50_000
    assert detail["pricing"]["reason_code"] == "s3_usage_assumptions_missing"
    assert detail["pricing"]["evidence_complete"] is False
    assert detail["pricing"]["lines"] == []
    assert detail["approval_allowed"] is False
    assert detail["approval_blockers"] == [
        "DURABLE_REMOTE_STATE_UNAVAILABLE",
        "COST_EVIDENCE_INCOMPLETE",
    ]
    assert detail["execution"] == "NOT_APPLIED_REVIEW_ONLY"
    assert detail["manifest_sha256"] == canonical_json_digest(artifact.manifest)
    assert "artifact_bucket" not in detail
    assert "artifact_key" not in detail
    assert "version-exact-1" not in repr(detail)
    assert len(store.saved) == 1

    with pytest.raises(IntegrityError, match="generated plan evidence is immutable"):
        db.execute(
            update(GeneratedPlanArtifact)
            .where(GeneratedPlanArtifact.id == artifact.id)
            .values(policy_verdict="DENY")
        )
    db.rollback()
    with pytest.raises(IntegrityError, match="generated plan evidence is immutable"):
        db.execute(delete(GeneratedPlanArtifact).where(GeneratedPlanArtifact.id == artifact.id))
    db.rollback()

    with pytest.raises(PermissionError, match="administrator role"):
        service.approve_generated_plan_artifact(founder(), artifact.id, artifact.manifest_sha256)

    with pytest.raises(PermissionError, match="administrator role"):
        service.approve_generated_plan_artifact(operator(), artifact.id, artifact.manifest_sha256)

    with pytest.raises(ValueError, match="durable remote Terraform state is unavailable"):
        service.approve_generated_plan_artifact(
            administrator(), artifact.id, artifact.manifest_sha256
        )
    assert (
        db.scalar(
            select(GeneratedPlanApproval.id).where(GeneratedPlanApproval.artifact_id == artifact.id)
        )
        is None
    )
    assert (
        service.infrastructure_plan_revision_detail(founder(), revision.id)["state"] == "SUBMITTED"
    )
    assert store.verified == []

    db.add(
        DataLifecycleRequest(
            id=str(uuid.uuid4()),
            organization_id=artifact.organization_id,
            request_type="DELETE",
            state="PROCESSING",
            requested_by_subject="user-administrator",
        )
    )
    db.commit()
    db.execute(delete(GeneratedPlanArtifact).where(GeneratedPlanArtifact.id == artifact.id))
    db.commit()
    assert (
        db.scalar(select(GeneratedPlanArtifact.id).where(GeneratedPlanArtifact.id == artifact.id))
        is None
    )


def test_generated_plan_review_displays_revision_bound_usage_assumptions(tmp_path):
    store = ArtifactStoreFixture()
    service, _ = service_with_artifact_store(store)
    usage = {
        "monthly_storage_gb": {"minimum": 10, "maximum": 20},
        "monthly_put_copy_post_list_requests": {"minimum": 100, "maximum": 200},
        "monthly_get_requests": {"minimum": 300, "maximum": 400},
        "monthly_internet_egress_gb": {"minimum": 0, "maximum": 5},
    }
    sqs_usage = {
        "monthly_standard_request_units": {"minimum": 10, "maximum": 20},
        "monthly_fifo_request_units": {"minimum": 0, "maximum": 0},
        "monthly_fair_queue_request_units": {"minimum": 0, "maximum": 0},
        "monthly_cross_region_transfer_gb": {"minimum": 0, "maximum": 0},
        "monthly_internet_egress_gb": {"minimum": 0, "maximum": 0},
    }
    rds_usage = {"monthly_backup_storage_gb_month": {"minimum": 1, "maximum": 2}}
    serverless_usage = {
        "lambda_functions": {
            "aws_lambda_function.api": {
                "monthly_invocations": {"minimum": 10, "maximum": 20},
                "average_billed_duration_ms": {"minimum": 10, "maximum": 20},
                "monthly_internet_egress_gb": {"minimum": 0, "maximum": 0},
                "monthly_cloudwatch_log_ingestion_gb": {"minimum": 0, "maximum": 0},
                "monthly_log_storage_gb_month": {"minimum": 0, "maximum": 0},
            }
        },
        "http_apis": {},
    }
    dynamodb_usage = {
        "tables": {
            "aws_dynamodb_table.records": {
                "monthly_read_request_units": {"minimum": 10, "maximum": 20},
                "monthly_write_request_units": {"minimum": 5, "maximum": 10},
                "monthly_storage_gb_month": {"minimum": 1, "maximum": 1},
                "monthly_pitr_storage_gb_month": {"minimum": 1, "maximum": 1},
            }
        }
    }
    project, _, revision = make_submitted_revision(
        service,
        usage_assumptions=usage,
        additional_pricing_assumptions={
            "sqs_pricing_usage_assumptions": sqs_usage,
            "rds_pricing_usage_assumptions": rds_usage,
            "serverless_pricing_usage_assumptions": serverless_usage,
            "dynamodb_pricing_usage_assumptions": dynamodb_usage,
        },
    )
    proposal, generated = generated_runner_result(tmp_path, revision, project)

    artifact = service.persist_generated_plan_artifact(
        founder(), revision.id, RUN_ID, proposal, generated
    )
    detail = service.generated_plan_artifact_detail(founder(), artifact.id)

    assert detail["pricing"]["usage_assumptions"] == usage
    assert detail["pricing"]["sqs_usage_assumptions"] == sqs_usage
    assert detail["pricing"]["rds_usage_assumptions"] == rds_usage
    assert detail["pricing"]["serverless_usage_assumptions"] == serverless_usage
    assert detail["pricing"]["dynamodb_usage_assumptions"] == dynamodb_usage
    assert detail["pricing"]["evidence_complete"] is False
    assert detail["approval_allowed"] is False

    artifact.manifest["pricing_evidence"]["dynamodb_usage_assumptions"] = {
        "tables": {"aws_dynamodb_table.records": {"untrusted": True}}
    }
    tampered_detail = service.generated_plan_artifact_detail(founder(), artifact.id)
    assert tampered_detail["pricing"]["dynamodb_usage_assumptions"] is None
    assert tampered_detail["pricing"]["lines"] == []
    assert tampered_detail["approval_allowed"] is False


def test_unpriced_resource_keeps_backend_free_plan_unapprovable(tmp_path):
    store = ArtifactStoreFixture()
    service, _ = service_with_artifact_store(store)
    project, _, revision = make_submitted_revision(service)
    proposal, generated = generated_runner_result(tmp_path, revision, project)

    artifact = service.persist_generated_plan_artifact(
        founder(), revision.id, RUN_ID, proposal, generated
    )

    detail = service.generated_plan_artifact_detail(founder(), artifact.id)

    assert detail["pricing"]["status"] == "INCOMPLETE"
    assert detail["pricing"]["evidence_complete"] is False
    assert detail["approval_allowed"] is False
    assert detail["approval_blockers"] == [
        "DURABLE_REMOTE_STATE_UNAVAILABLE",
        "COST_EVIDENCE_INCOMPLETE",
    ]
    assert detail["state"] == "BLOCKED_NO_REMOTE_STATE"
    with pytest.raises(ValueError, match="durable remote Terraform state is unavailable"):
        service.approve_generated_plan_artifact(
            administrator(), artifact.id, artifact.manifest_sha256
        )


def test_remote_state_plan_with_closed_boundary_cannot_be_approved(tmp_path, monkeypatch):
    store = ArtifactStoreFixture()
    service, _ = service_with_artifact_store(store)
    project, _, revision = make_submitted_revision(service)
    proposal, generated = generated_runner_result(tmp_path, revision, project)
    original_manifest_builder = service_module.generated_plan_manifest

    def manifest_with_closed_remote_boundary(**kwargs):
        manifest = original_manifest_builder(**kwargs)
        manifest["planning_boundary"] = {
            "mode": "TENANT_ISOLATED_HTTP_STATE",
            "approval_allowed": False,
            "execution_allowed": False,
        }
        manifest["remote_state"] = {
            "state_id": "12345678-1234-4234-8234-123456789012",
            "scope_sha256": "c" * 64,
        }
        return manifest

    monkeypatch.setattr(
        service_module, "generated_plan_manifest", manifest_with_closed_remote_boundary
    )
    artifact = service.persist_generated_plan_artifact(
        founder(), revision.id, RUN_ID, proposal, generated
    )

    detail = service.generated_plan_artifact_detail(founder(), artifact.id)
    assert detail["approval_allowed"] is False
    assert detail["approval_blockers"] == [
        "PLANNING_BOUNDARY_BLOCKED",
        "COST_EVIDENCE_INCOMPLETE",
    ]
    with pytest.raises(ValueError, match="execution boundary does not allow approval"):
        service.approve_generated_plan_artifact(
            administrator(), artifact.id, artifact.manifest_sha256
        )


def test_generated_plan_approval_rejects_manifest_digest_tampering(tmp_path):
    store = ArtifactStoreFixture()
    service, _ = service_with_artifact_store(store)
    project, _, revision = make_submitted_revision(service)
    proposal, generated = generated_runner_result(tmp_path, revision, project)
    artifact = service.persist_generated_plan_artifact(
        founder(), revision.id, RUN_ID, proposal, generated
    )

    with pytest.raises(ValueError, match="digest does not match"):
        service.approve_generated_plan_artifact(administrator(), artifact.id, "0" * 64)

    original_digest = artifact.manifest_sha256
    artifact.manifest["pricing"]["status"] = "COMPLETE"
    with pytest.raises(ValueError, match="manifest failed integrity"):
        service.approve_generated_plan_artifact(administrator(), artifact.id, original_digest)
    assert not service.db.scalar(
        select(GeneratedPlanApproval.id).where(GeneratedPlanApproval.artifact_id == artifact.id)
    )


def test_submitted_generated_plan_rejects_stale_revision(tmp_path):
    store = ArtifactStoreFixture()
    service, _ = service_with_artifact_store(store)
    project, _, revision = make_submitted_revision(service)
    proposal, generated = generated_runner_result(tmp_path, revision, project)

    parent_plan = service._infrastructure_plan(founder(), revision.infrastructure_plan_id)
    service._new_infrastructure_plan_revision(
        parent_plan,
        founder(),
        revision.content,
        revision.revision_number + 1,
    )
    service.db.commit()

    with pytest.raises(ValueError, match="stale because a newer revision exists"):
        service.persist_generated_plan_artifact(
            founder(), revision.id, str(uuid.uuid4()), proposal, generated
        )
    assert store.saved == []


def test_submitted_generated_plan_rejects_customer_revision_tampering(tmp_path):
    store = ArtifactStoreFixture()
    service, _ = service_with_artifact_store(store)
    project, _, revision = make_submitted_revision(service)
    proposal, generated = generated_runner_result(tmp_path, revision, project)
    revision.content = {
        **revision.content,
        "target": {**revision.content["target"], "region": "eu-west-1"},
    }

    with pytest.raises(ValueError, match="revision failed integrity verification"):
        service.persist_generated_plan_artifact(
            founder(), revision.id, str(uuid.uuid4()), proposal, generated
        )
    assert store.saved == []


def test_generated_plan_persistence_rejects_denied_policy_and_wrong_parent_state(tmp_path):
    store = ArtifactStoreFixture()
    service, _ = service_with_artifact_store(store)
    project, _, revision = make_approved_revision(service)
    proposal, generated = generated_runner_result(tmp_path, revision, project)
    denied = GeneratedPlanPolicyResult(PlanPolicyVerdict.DENY, "generated-plan-policy-test", ())
    generated = GeneratedTerraformPlan(**(generated.__dict__ | {"policy": denied}))

    with pytest.raises(ValueError, match="trusted runner evidence"):
        service.persist_generated_plan_artifact(
            founder(), revision.id, str(uuid.uuid4()), proposal, generated
        )
    assert store.saved == []


@pytest.mark.parametrize(
    "scope_change",
    [
        {"workspace_id": "another-workspace"},
        {"project_id": "another-project"},
        {"plan_id": "another-plan"},
        {"revision_id": "another-revision"},
    ],
)
def test_generated_plan_persistence_rejects_cross_scope_ownership(tmp_path, scope_change):
    store = ArtifactStoreFixture()
    service, _ = service_with_artifact_store(store)
    project, _, revision = make_approved_revision(service)
    proposal, generated = generated_runner_result(tmp_path, revision, project)
    scope_values = {
        "organization_id": founder().organization_id,
        "workspace_id": founder().organization_id,
        "project_id": project.id,
        "plan_id": revision.infrastructure_plan_id,
        "revision_id": revision.id,
    }
    scope_values.update(scope_change)
    other_scope = PlanOwnershipScope(**scope_values)
    generated = GeneratedTerraformPlan(
        **(
            generated.__dict__
            | {
                "ownership_scope_sha256": other_scope.scope_sha256(),
                "ownership_plan_id_sha256": other_scope.plan_id_sha256(),
            }
        )
    )

    with pytest.raises(ValueError, match="trusted runner evidence"):
        service.persist_generated_plan_artifact(
            founder(), revision.id, str(uuid.uuid4()), proposal, generated
        )

    assert store.saved == []


def test_generated_plan_policy_rejects_deny_finding_even_with_reviewable_verdict(tmp_path):
    store = ArtifactStoreFixture()
    service, _ = service_with_artifact_store(store)
    project, _, revision = make_approved_revision(service)
    proposal, generated = generated_runner_result(tmp_path, revision, project)
    contradictory_policy = GeneratedPlanPolicyResult(
        PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW,
        "generated-plan-policy-test",
        (PlanPolicyFinding("public_database", "deny", "aws_db_instance.db", "Public database."),),
    )
    generated = GeneratedTerraformPlan(**(generated.__dict__ | {"policy": contradictory_policy}))

    with pytest.raises(ValueError, match="trusted runner evidence"):
        service.persist_generated_plan_artifact(
            founder(), revision.id, str(uuid.uuid4()), proposal, generated
        )
    assert store.saved == []


def test_generated_plan_persistence_binds_proposal_to_exact_customer_revision(tmp_path):
    store = ArtifactStoreFixture()
    service, _ = service_with_artifact_store(store)
    project, _, revision = make_approved_revision(service)
    proposal, generated = generated_runner_result(tmp_path, revision, project)
    detached_proposal = proposal.model_copy(update={"context_digest": "f" * 64})
    generated = GeneratedTerraformPlan(
        **(
            generated.__dict__
            | {
                "proposal_sha256": hashlib.sha256(
                    json.dumps(
                        detached_proposal.model_dump(mode="json"),
                        sort_keys=True,
                        separators=(",", ":"),
                    ).encode()
                ).hexdigest(),
                "context_sha256": "f" * 64,
            }
        )
    )

    with pytest.raises(ValueError, match="trusted runner evidence"):
        service.persist_generated_plan_artifact(
            founder(), revision.id, str(uuid.uuid4()), detached_proposal, generated
        )
    assert store.saved == []


def test_generated_plan_review_routes_are_tenant_scoped_and_admin_only(tmp_path):
    store = ArtifactStoreFixture()
    service, _ = service_with_file_database(store, tmp_path / "api-test.db")
    project, _, revision = make_submitted_revision(service)
    proposal, generated = generated_runner_result(tmp_path, revision, project)
    artifact = service.persist_generated_plan_artifact(
        founder(), revision.id, str(uuid.uuid4()), proposal, generated
    )

    app.dependency_overrides[product_service] = lambda: service
    try:
        with TestClient(app) as client:
            detail = client.get(
                f"/api/v1/generated-plan-artifacts/{artifact.id}",
                headers={"Authorization": f"Bearer {issue_local_token('founder')}"},
            )
            assert detail.status_code == 200
            assert detail.json()["manifest_sha256"] == artifact.manifest_sha256
            assert "artifact_key" not in detail.text

            cross_tenant = client.get(
                f"/api/v1/generated-plan-artifacts/{artifact.id}",
                headers={"Authorization": f"Bearer {issue_local_token('other-tenant')}"},
            )
            assert cross_tenant.status_code == 403

            operator_attempt = client.post(
                f"/api/v1/generated-plan-artifacts/{artifact.id}/approve",
                json={"manifest_sha256": artifact.manifest_sha256},
                headers={"Authorization": f"Bearer {issue_local_token('operator')}"},
            )
            assert operator_attempt.status_code == 403

            approval_blocked = client.post(
                f"/api/v1/generated-plan-artifacts/{artifact.id}/approve",
                json={"manifest_sha256": artifact.manifest_sha256},
                headers={"Authorization": f"Bearer {issue_local_token('administrator')}"},
            )
            assert approval_blocked.status_code == 409
            assert "durable remote Terraform state is unavailable" in approval_blocked.text
            assert (
                service.infrastructure_plan_revision_detail(founder(), revision.id)["state"]
                == "SUBMITTED"
            )
    finally:
        app.dependency_overrides.pop(product_service, None)


def test_generated_plan_apply_request_is_closed_until_runner_is_ready(tmp_path, monkeypatch):
    store = ArtifactStoreFixture()
    service, db = service_with_artifact_store(store)
    monkeypatch.delenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY", raising=False)

    with pytest.raises(ValueError, match="runner is not ready"):
        service.create_generated_plan_apply_run(
            administrator(),
            "missing-artifact",
            "a" * 64,
            "request-key-for-apply-001",
        )

    assert db.scalar(select(GeneratedPlanApplyRun.id)) is None


def test_generated_plan_apply_worker_stays_inert_until_runner_is_ready(monkeypatch):
    store = ArtifactStoreFixture()
    service, _db = service_with_artifact_store(store)
    monkeypatch.setenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY", "false")

    assert service.run_next_generated_plan_apply_run() is False


def test_generated_plan_apply_wakeup_only_sends_for_queued_runs():
    store = ArtifactStoreFixture()
    service, _db = service_with_artifact_store(store)
    wakeups = []
    service._wake_worker = lambda kind, run_id: wakeups.append((kind, run_id))

    queued = SimpleNamespace(id="queued-apply-run", state="QUEUED")
    service._wake_generated_plan_apply_run(queued)
    for state in ("DISPATCHING", "BUILD_STARTED", "RECONCILIATION_REQUIRED"):
        service._wake_generated_plan_apply_run(
            SimpleNamespace(id=f"{state.lower()}-apply-run", state=state)
        )

    assert wakeups == [("generated_plan_apply_run", "queued-apply-run")]
