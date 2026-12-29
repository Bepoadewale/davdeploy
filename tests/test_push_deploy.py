"""Deploy on push: the webhook, the standing approval, and each step of a push."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest
from davdeploy.generated_plan_inspection import (
    TerraformPlanInspectionError,
    verified_change_actions,
)
from davdeploy.models import (
    AuditEvent,
    GeneratedPlanArtifact,
    GeneratedPlanRun,
    ProductUser,
    PushDeployment,
)
from davdeploy.push_deploy import (
    PushDeployError,
    PushDeploys,
    github_repository,
    image_or_settings_only,
    push_event,
    same_infrastructure_request,
)
from sqlalchemy import select
from test_generated_plan_review import make_submitted_revision
from test_nova_lifecycle_updates import _apply, _ready_with_artifact
from test_nova_plan_runs import service_with_dispatcher
from test_product import founder, workspace_admin

COMMIT = "a" * 40
BUILD_OLD = "11111111-1111-4111-8111-111111111111"
BUILD_NEW = "22222222-2222-4222-8222-222222222222"


def _change(resource_type, *actions, address=None):
    return {"address": address or f"{resource_type}.main", "resource_type": resource_type, "actions": list(actions)}


# What counts as only a new build or new settings.

@pytest.mark.parametrize("changes", [
    [],
    [_change("aws_ecs_express_gateway_service", "update"), _change("aws_vpc", "no-op")],
    [_change("aws_lambda_function", "update")],
    [_change("aws_ecs_task_definition", "create", "delete"), _change("aws_ecs_service", "update")],
    [_change("aws_launch_template", "update"), _change("aws_instance", "delete", "create"),
     _change("terraform_data", "delete", "create")],
    [_change("aws_cloudfront_distribution", "update"), _change("aws_caller_identity", "read")],
])
def test_a_new_build_or_settings_is_covered(changes):
    assert image_or_settings_only(changes) is None


@pytest.mark.parametrize("changes,reason", [
    ([_change("aws_security_group", "create")], "aws_security_group.main would create"),
    ([_change("aws_rds_cluster", "update")], "aws_rds_cluster.main would update"),
    ([_change("aws_lambda_function", "delete")], "would delete"),
    ([_change("aws_ecs_express_gateway_service", "delete", "create")], "would delete/create"),
    ([_change("aws_ecs_task_definition", "create")], "would create"),
    (None, "no record"),
])
def test_anything_else_needs_a_person(changes, reason):
    assert reason in image_or_settings_only(changes)


def test_a_request_may_differ_only_in_its_build_and_settings():
    deployed = {"revision_id": "r", "custom_domain": {"hostname": "a.example.com", "attach": True},
                "apply_access_policy_version": "v1", "source_artifact_run_id": BUILD_OLD,
                "app_settings": {"variables": {"A": "1"}}}
    pushed = {**deployed, "source_artifact_run_id": BUILD_NEW, "app_settings": {"variables": {"A": "2"}}}
    assert same_infrastructure_request(pushed, deployed)
    assert same_infrastructure_request({**pushed, "rollback_of_apply_run_id": "x"}, deployed)
    assert not same_infrastructure_request({**pushed, "custom_domain": None}, deployed)
    assert not same_infrastructure_request({**pushed, "apply_access_policy_version": "v2"}, deployed)
    assert not same_infrastructure_request({**pushed, "revision_id": "other"}, deployed)
    assert not same_infrastructure_request(None, deployed)


def test_the_change_list_must_match_the_signed_counts():
    counts = {"create_count": 1, "update_count": 1, "delete_count": 0, "replacement_count": 1,
              "read_count": 0, "no_op_count": 1}
    changes = [_change("aws_sqs_queue", "create"), _change("aws_lambda_function", "update"),
               _change("terraform_data", "delete", "create"), _change("aws_vpc", "no-op")]
    assert verified_change_actions(changes, counts) == changes
    with pytest.raises(TerraformPlanInspectionError, match="does not match"):
        verified_change_actions(changes[1:], counts)
    with pytest.raises(TerraformPlanInspectionError, match="invalid"):
        verified_change_actions([{**changes[0], "before": {"secret": "x"}}], counts)
    with pytest.raises(TerraformPlanInspectionError, match="invalid"):
        verified_change_actions([_change("aws_vpc", "explode")], counts)


def test_only_a_push_of_a_branch_is_deployed():
    def body(**fields):
        return json.dumps({"ref": "refs/heads/main", "after": COMMIT,
                           "repository": {"full_name": "Example/Nova-Artifact"}, **fields}).encode()

    assert push_event("push", body()) == ("example/nova-artifact", "main", COMMIT)
    assert push_event("push", body(ref="refs/tags/v1")) is None
    assert push_event("push", body(deleted=True, after="0" * 40)) is None
    assert push_event("issues", body()) is None
    with pytest.raises(PushDeployError):
        push_event("push", body(after="not-a-commit"))
    with pytest.raises(PushDeployError):
        push_event("push", b"{not json")


@pytest.mark.parametrize("url,repository", [
    ("https://github.com/Example/Nova-Artifact", "example/nova-artifact"),
    ("https://github.com/example/site.git", "example/site"),
    ("https://gitlab.com/example/site", None),
    ("https://github.com/example", None),
    (None, None),
])
def test_only_a_github_repository_can_deploy_on_push(url, repository):
    assert github_repository(url) == repository


# The setting and the webhook.

def _deployed(service, db, *, build=BUILD_OLD):
    project, _, revision = make_submitted_revision(service)
    run, artifact = _ready_with_artifact(service, db, revision, "push-deploy-base-0001",
                                         expires_in=timedelta(days=5), manifest_sha256="1" * 64)
    run.request_document = {**run.request_document, "source_artifact_run_id": build}
    run.request_sha256 = "0" * 64  # so a later plan request is a new run, as a new build makes it
    db.commit()
    applied = _apply(db, project, revision, artifact, state="APPLIED_HEALTHY", minutes=-60, index=1)
    return project, revision, run, applied


def _signed(secret, payload):
    body = json.dumps(payload).encode()
    return body, "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _push(commit=COMMIT, ref="refs/heads/main", repository="example/nova-artifact"):
    return {"ref": ref, "after": commit, "repository": {"full_name": repository}}


def test_only_an_administrator_turns_it_on_and_the_secret_is_shown_once(monkeypatch):
    monkeypatch.setenv("DAVDEPLOY_PUBLIC_API_URL", "https://api.example.test")
    service, db, _, _ = service_with_dispatcher()
    project, _, _ = make_submitted_revision(service)
    with pytest.raises(PermissionError):
        service.push_deploys.configure(founder(), project.id, auto_apply=True)

    issued = service.push_deploys.configure(workspace_admin(), project.id, auto_apply=True)
    assert len(issued["secret"]) == 64
    assert issued["payload_url"].startswith("https://api.example.test/api/v1/push-webhooks/")
    assert issued["auto_apply"] and issued["approver_subject"] == workspace_admin().subject
    assert "secret" not in service.push_deploys.status(founder(), project.id)

    # Changing the standing approval keeps the webhook; only a rotation issues a new one.
    changed = service.push_deploys.configure(workspace_admin(), project.id, auto_apply=False)
    assert "secret" not in changed and changed["payload_url"] == issued["payload_url"]
    assert changed["approver_subject"] is None
    rotated = service.push_deploys.configure(workspace_admin(), project.id, auto_apply=False, rotate_secret=True)
    assert rotated["secret"] != issued["secret"] and rotated["payload_url"] != issued["payload_url"]

    assert not service.push_deploys.disable(workspace_admin(), project.id)["enabled"]
    events = {event.action for event in db.scalars(select(AuditEvent)).all()}
    assert {"project.push_deploy_set", "project.push_deploy_removed"} <= events
    assert not any(issued["secret"] in json.dumps(event.detail) for event in db.scalars(select(AuditEvent)).all())


def test_the_webhook_needs_its_own_projects_signature():
    service, db, _, _ = service_with_dispatcher()
    project, _, _, _ = _deployed(service, db)
    issued = service.push_deploys.configure(workspace_admin(), project.id, auto_apply=True)
    hook = issued["payload_url"].rsplit("/", 1)[1]
    body, signature = _signed(issued["secret"], _push())

    for hook_id, sig in ((hook, "sha256=" + "0" * 64), (hook, ""), ("f" * 32, signature), ("../x", signature)):
        with pytest.raises(PermissionError, match="signature"):
            service.push_deploys.receive(hook_id, event="push", delivery_id="d-1", signature=sig, body=body)
    # Another project's secret does not sign this one's webhook.
    other = service.create_project(founder(), "another-push-project", "https://github.com/example/other", "main")
    other_secret = service.push_deploys.configure(workspace_admin(), other.id, auto_apply=True)["secret"]
    body, forged = _signed(other_secret, _push())
    with pytest.raises(PermissionError):
        service.push_deploys.receive(hook, event="push", delivery_id="d-2", signature=forged, body=body)
    assert db.scalars(select(PushDeployment)).all() == []

    ping, ping_signature = _signed(issued["secret"], {"zen": "hi"})
    assert service.push_deploys.receive(hook, event="ping", delivery_id="d-3", signature=ping_signature,
                                        body=ping)["status"] == "PONG"


def test_a_signed_push_of_the_deployed_branch_is_recorded_once(monkeypatch):
    service, db, _, _ = service_with_dispatcher()
    woken = []
    monkeypatch.setattr(service, "_wake_worker", lambda kind, job_id: woken.append((kind, job_id)))
    project, _, _, _ = _deployed(service, db)
    issued = service.push_deploys.configure(workspace_admin(), project.id, auto_apply=True)
    hook = issued["payload_url"].rsplit("/", 1)[1]

    def receive(payload, delivery):
        body, signature = _signed(issued["secret"], payload)
        return service.push_deploys.receive(hook, event="push", delivery_id=delivery, signature=signature,
                                            body=body)

    assert receive(_push(ref="refs/heads/feature"), "d-10") == {"status": "IGNORED", "reason": "another branch"}
    assert receive(_push(repository="someone/else"), "d-11")["reason"] == "another repository"
    accepted = receive(_push(), "d-12")
    assert accepted["status"] == "ACCEPTED" and accepted["state"] == "RECEIVED"
    assert [item for item in woken if item[0] == "push_deployment"] == [("push_deployment", accepted["push_id"])]
    assert receive(_push(), "d-12") == {"status": "DUPLICATE", "push_id": accepted["push_id"]}
    push = db.get(PushDeployment, accepted["push_id"])
    assert push.commit_sha == COMMIT and push.project_id == project.id


def test_a_push_before_any_deploy_says_to_deploy_once(monkeypatch):
    service, db, _, _ = service_with_dispatcher()
    monkeypatch.setattr(service, "_wake_worker", lambda kind, job_id: None)
    project, _, _ = make_submitted_revision(service)
    issued = service.push_deploys.configure(workspace_admin(), project.id, auto_apply=True)
    body, signature = _signed(issued["secret"], _push())
    result = service.push_deploys.receive(issued["payload_url"].rsplit("/", 1)[1], event="push",
                                          delivery_id="d-20", signature=signature, body=body)
    assert result["state"] == "FAILED"
    assert "Deploy this project once" in db.get(PushDeployment, result["push_id"]).detail


# The steps.

def _recorded(service, db, project, *, state="RECEIVED", created=None, **fields):
    push = PushDeployment(organization_id=project.organization_id, project_id=project.id,
                          delivery_id=f"d-{datetime.now(UTC).timestamp()}-{state}", commit_sha=COMMIT, state=state,
                          **fields)
    if created is not None:
        push.created_at = created
    db.add(push)
    db.commit()
    return push


def _artifact_for(db, run, key, changes=(("aws_ecs_express_gateway_service", "update"),)):
    """The saved plan a finished plan run leaves, as in test_nova_lifecycle_updates."""
    artifact = GeneratedPlanArtifact(
        organization_id=run.organization_id, project_id=run.project_id, revision_id=run.revision_id,
        run_id=run.runner_run_id, target_account_id="123456789012", region="us-east-1",
        terraform_version="1.14.7", aws_provider_version="5.100.0", provider_lockfile_sha256="1" * 64,
        proposal_sha256="2" * 64, context_sha256="3" * 64, configuration_sha256="4" * 64,
        saved_plan_sha256="5" * 64, policy_sha256="6" * 64, manifest_sha256="8" * 64, manifest={},
        policy_version="v1", policy_verdict="REVIEW_REQUIRED", artifact_bucket="b", artifact_key=f"k-{key}",
        artifact_version_id="v", artifact_size_bytes=1, created_by_subject=founder().subject,
        change_actions=None if changes is None else [_change(kind, *actions) for kind, *actions in changes],
        expires_at=datetime.now(UTC) + timedelta(days=5))
    db.add(artifact)
    db.flush()
    run.state = "PLAN_READY_REVIEW_ONLY"
    run.result_metadata = {"artifact_id": artifact.id}
    db.commit()
    return artifact


def test_each_step_is_one_administrators_call_and_a_covered_plan_deploys(monkeypatch):
    service, db, _, _ = service_with_dispatcher()
    project, revision, _, _ = _deployed(service, db)
    service.push_deploys.configure(workspace_admin(), project.id, auto_apply=True)
    calls = []

    def packaging(principal, revision_id, **kwargs):
        calls.append(("package", principal.subject, kwargs["source_commit"],
                      kwargs["serverless_operation"], kwargs["_source_commit_from_verified_push"]))
        return {"id": BUILD_NEW}

    monkeypatch.setattr(service, "create_cloud_execution_run_for_revision", packaging)
    monkeypatch.setattr(service, "queue_cloud_execution_run",
                        lambda principal, run_id, digest, confirmation: calls.append(("queue", run_id, confirmation)))
    push = _recorded(service, db, project)
    assert service.run_next_push_deployment()
    push = db.get(PushDeployment, push.id)
    assert push.state == "PACKAGING" and push.packaging_run_id == BUILD_NEW and push.revision_id == revision.id
    assert calls[0] == ("package", workspace_admin().subject, COMMIT, "build-artifact", True)

    # Packaging still running: nothing moves.
    packaging = {"state": "BUILD_STARTED"}
    monkeypatch.setattr(PushDeploys, "_packaging_state", lambda self, run_id: packaging["state"])
    assert not service.run_next_push_deployment()
    packaging["state"] = "ARTIFACT_READY"
    planned = {}

    real_plan = service.request_generated_plan_run

    def plan(principal, revision_id, digest, key, *, pinned=None, mode="apply"):
        planned.update(pinned=pinned, key=key, subject=principal.subject)
        view = real_plan(principal, revision_id, digest, key, pinned=pinned)
        artifact = _artifact_for(db, db.get(GeneratedPlanRun, view["id"]), key)
        artifact_changes[artifact.id] = artifact
        return view

    artifact_changes: dict = {}
    monkeypatch.setattr(service, "request_generated_plan_run", plan)
    assert service.run_next_push_deployment()
    push = db.get(PushDeployment, push.id)
    assert push.state == "PLANNING" and planned["pinned"] == {"source_artifact_run_id": BUILD_NEW}
    assert planned["key"] == f"push-{push.id}"

    # The plan only replaces the image: once the permission check passes it is approved and applied.
    (artifact,) = artifact_changes.values()
    preflight = {"status": "RUNNING"}
    monkeypatch.setattr(service, "_permission_preflight_view", lambda found: dict(preflight))
    approvals = []
    monkeypatch.setattr(service, "approve_generated_plan_artifact",
                        lambda principal, artifact_id, digest: approvals.append((principal.subject, artifact_id)))
    monkeypatch.setattr(service, "create_generated_plan_apply_run",
                        lambda principal, artifact_id, digest, key: {"id": "apply-1"})
    assert not service.run_next_push_deployment()
    preflight["status"] = "PASSED"
    assert service.run_next_push_deployment()
    push = db.get(PushDeployment, push.id)
    assert push.state == "APPLYING" and push.apply_run_id == "apply-1"
    assert approvals == [(workspace_admin().subject, artifact.id)]
    used = db.scalar(select(AuditEvent).where(AuditEvent.action == "generated_plan.standing_approval_used"))
    assert used.actor_subject == workspace_admin().subject and used.detail["push_id"] == push.id


@pytest.mark.parametrize("auto_apply,changes,request_change,reason", [
    (False, (), {}, "waits for an administrator's approval"),
    (True, (("aws_security_group", "create"),), {}, "aws_security_group.main would create"),
    (True, (), {"custom_domain": {"hostname": "new.example.com", "attach": False}}, "changes more than the build"),
    (True, None, {}, "no record of its resource changes"),
])
def test_a_plan_the_standing_approval_does_not_cover_waits(monkeypatch, auto_apply, changes, request_change,
                                                            reason):
    service, db, _, _ = service_with_dispatcher()
    project, revision, deployed_run, _ = _deployed(service, db)
    service.push_deploys.configure(workspace_admin(), project.id, auto_apply=auto_apply)
    view = service.request_generated_plan_run(founder(), revision.id, revision.content_digest,
                                              "push-deploy-new-0003")
    new_run = db.get(GeneratedPlanRun, view["id"])
    new_run.request_document = {**deployed_run.request_document, "source_artifact_run_id": BUILD_NEW,
                                **request_change}
    db.commit()
    artifact = _artifact_for(db, new_run, "push-deploy-new-0003", changes)
    monkeypatch.setattr(service, "approve_generated_plan_artifact",
                        lambda *args: pytest.fail("not covered by the standing approval"))
    push = _recorded(service, db, project, state="PLANNING", plan_run_id=new_run.id, revision_id=revision.id)
    assert service.run_next_push_deployment()
    push = db.get(PushDeployment, push.id)
    assert push.state == "AWAITING_APPROVAL" and reason in push.detail and push.artifact_id == artifact.id


def test_an_administrator_who_lost_the_role_stops_the_push():
    service, db, _, _ = service_with_dispatcher()
    project, _, _, _ = _deployed(service, db)
    service.push_deploys.configure(workspace_admin(), project.id, auto_apply=True)
    member = db.scalar(select(ProductUser).where(ProductUser.subject == workspace_admin().subject))
    member.role = "developer"
    db.commit()
    push = _recorded(service, db, project)
    assert service.run_next_push_deployment()
    push = db.get(PushDeployment, push.id)
    assert push.state == "FAILED" and "no longer an administrator" in push.detail


def test_a_later_push_supersedes_one_not_yet_deploying_and_a_stuck_one_times_out():
    service, db, _, _ = service_with_dispatcher()
    project, _, _, _ = _deployed(service, db)
    service.push_deploys.configure(workspace_admin(), project.id, auto_apply=True)
    older = _recorded(service, db, project, created=datetime.now(UTC) - timedelta(minutes=5))
    _recorded(service, db, project, state="AWAITING_APPROVAL")
    assert service.push_deploys.advance(older)
    assert db.get(PushDeployment, older.id).state == "SUPERSEDED"

    stuck = _recorded(service, db, project, state="APPLYING", apply_run_id="missing",
                      created=datetime.now(UTC) - timedelta(hours=4))
    service.push_deploys.advance(stuck)
    assert db.get(PushDeployment, stuck.id).state == "FAILED"


def test_turning_it_off_stops_pushes_in_flight():
    service, db, _, _ = service_with_dispatcher()
    project, _, _, _ = _deployed(service, db)
    service.push_deploys.configure(workspace_admin(), project.id, auto_apply=True)
    push = _recorded(service, db, project)
    service.push_deploys.disable(workspace_admin(), project.id)
    assert service.run_next_push_deployment()
    assert db.get(PushDeployment, push.id).detail == "Deploy on push was turned off."


@pytest.mark.parametrize("state,outcome", [
    ("APPLIED_HEALTHY", "APPLIED"), ("APPLIED_UNHEALTHY", "FAILED"), ("FAILED", "FAILED"), ("RUNNING", "APPLYING"),
])
def test_the_push_ends_with_its_deploy(state, outcome):
    service, db, _, _ = service_with_dispatcher()
    project, revision, _, _ = _deployed(service, db)
    service.push_deploys.configure(workspace_admin(), project.id, auto_apply=True)
    run = _apply(db, project, revision, None, state=state, minutes=0, index=2)
    push = _recorded(service, db, project, state="APPLYING", apply_run_id=run.id)
    service.push_deploys.advance(push)
    assert db.get(PushDeployment, push.id).state == outcome


def test_the_cli_saves_the_webhook_secret_readable_only_by_you_and_never_prints_it(tmp_path):
    import os
    import stat

    import httpx
    from davdeploy import cli
    from davdeploy.lifecycle_client import ProductApiClient

    secret = "s" * 64
    seen = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, json.loads(request.content or b"null")))
        return httpx.Response(200, json={"enabled": True, "payload_url": "https://api.example.test/api/v1/push-webhooks/x",
                                         "auto_apply": True, "secret": secret})

    client = ProductApiClient("https://api.example.test", "token", httpx.Client(transport=httpx.MockTransport(answer)))
    result = cli.run(cli._parser().parse_args(["set-push-deploy", "--project-id", "p-1", "--auto-apply",
                                               "--directory", str(tmp_path)]), client)
    assert seen == [("PUT", "/api/v1/projects/p-1/push-deploy", {"auto_apply": True, "rotate_secret": False})]
    assert secret not in json.dumps(result)
    path = result["secret_path"]
    with open(path) as handle:
        assert handle.read().strip() == secret
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert "Payload URL https://api.example.test/api/v1/push-webhooks/x" in result["next"]


def test_a_push_read_back_with_less_precision_is_not_older_than_itself(monkeypatch):
    # The Aurora Data API can return created_at truncated; the push must still go ahead.
    from sqlalchemy.orm.attributes import set_committed_value

    service, db, _, _ = service_with_dispatcher()
    project, _, _, _ = _deployed(service, db)
    service.push_deploys.configure(workspace_admin(), project.id, auto_apply=True)
    monkeypatch.setattr(service, "create_cloud_execution_run_for_revision", lambda *a, **k: {"id": BUILD_NEW})
    monkeypatch.setattr(service, "queue_cloud_execution_run", lambda *a, **k: None)
    stored = datetime(2026, 12, 28, 19, 7, 24, 573495, tzinfo=UTC)
    push = _recorded(service, db, project, created=stored)
    set_committed_value(push, "created_at", stored.replace(microsecond=573000))
    assert service.push_deploys.advance(push)
    assert db.get(PushDeployment, push.id).state == "PACKAGING"


def test_of_two_pushes_in_the_same_second_only_the_later_goes_ahead():
    service, db, _, _ = service_with_dispatcher()
    project, _, _, _ = _deployed(service, db)
    service.push_deploys.configure(workspace_admin(), project.id, auto_apply=True)
    second = datetime(2026, 12, 28, 19, 7, 24, tzinfo=UTC)
    earlier = _recorded(service, db, project, created=second.replace(microsecond=200000))
    later = _recorded(service, db, project, created=second.replace(microsecond=700000))
    assert service.push_deploys.advance(earlier)
    assert db.get(PushDeployment, earlier.id).state == "SUPERSEDED"
    assert db.get(PushDeployment, later.id).state == "RECEIVED"


def test_a_push_whose_plan_result_was_refused_fails_instead_of_waiting(monkeypatch):
    """Live push 43aaa84a stayed PLANNING: its plan run was RECONCILIATION_REQUIRED, never a plan."""
    service, db, _, _ = service_with_dispatcher()
    project, revision, _, _ = _deployed(service, db)
    service.push_deploys.configure(workspace_admin(), project.id, auto_apply=True)
    view = service.request_generated_plan_run(workspace_admin(), revision.id, revision.content_digest, "push-refused-0000000001")
    run = db.get(GeneratedPlanRun, view["id"])
    push = _recorded(service, db, project, state="PLANNING", revision_id=revision.id, plan_run_id=run.id)
    assert not service.push_deploys.advance(push) or db.get(PushDeployment, push.id).state == "PLANNING"
    run.state, run.error_code = "RECONCILIATION_REQUIRED", "PLAN_RESULT_RECONCILIATION_REQUIRED"
    db.commit()
    assert service.push_deploys.advance(push)
    push = db.get(PushDeployment, push.id)
    assert push.state == "FAILED" and "could not be verified" in push.detail
