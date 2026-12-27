"""A teardown keeps its database's final snapshot unless the customer chooses to discard it."""

from types import SimpleNamespace

import pytest
from davdeploy.domain import GeneratedPlanApplyRequest
from davdeploy.service import ProductService
from pydantic import ValidationError

SNAPSHOT = "davdeploy-793299cdaef585050a65-final-75990aa8869f"
RDS_POLICY = {"Statement": [{"Effect": "Allow", "Action": ["ecs:*", "rds:*"],
                             "Resource": ["arn:aws:rds:us-east-1:123456789012:*:davdeploy-793299cdaef585050a65-*"]}]}
TEARDOWN_SUMMARY = {"create_count": 0, "update_count": 0, "replacement_count": 0, "delete_count": 14}


def _source(mode):
    return SimpleNamespace(request_document={"plan_mode": mode})


def _manifest(policy=RDS_POLICY, summary=TEARDOWN_SUMMARY):
    return {"summary": summary, "customer_apply_access": {"session_policy": policy}}


def test_the_request_keeps_the_snapshot_unless_discard_is_chosen():
    digest = "a" * 64
    assert GeneratedPlanApplyRequest(manifest_sha256=digest).database_final_snapshot == "RETAIN"
    assert GeneratedPlanApplyRequest(
        manifest_sha256=digest, database_final_snapshot="DISCARD").database_final_snapshot == "DISCARD"
    with pytest.raises(ValidationError):
        GeneratedPlanApplyRequest(manifest_sha256=digest, database_final_snapshot="SKIP")


def test_the_choice_is_offered_only_for_a_teardown_that_deletes_a_database():
    offered = ProductService._teardown_deletes_database
    assert offered(_manifest(), _source("destroy"))
    # A deployment, a teardown with no database, or a plan that also creates: no choice.
    assert not offered(_manifest(), _source("apply"))
    assert not offered(_manifest(policy={"Statement": [{"Effect": "Allow", "Action": "s3:*", "Resource": "*"}]}),
                       _source("destroy"))
    assert not offered(_manifest(summary={**TEARDOWN_SUMMARY, "create_count": 1}), _source("destroy"))
    assert not offered(_manifest(policy={"Statement": [{"Effect": "Deny", "Action": "rds:*", "Resource": "*"}]}),
                       _source("destroy"))
    assert not offered(None, _source("destroy")) and not offered(_manifest(), None)


def _finished(state, teardown, region="us-east-1"):
    return SimpleNamespace(state=state, result_metadata={"teardown": teardown},
                           request_document={"target": {"account_id": "123456789012", "region": region}})


def test_a_finished_teardown_says_what_happened_to_each_snapshot():
    snapshots = ProductService._database_snapshots
    kept = {"status": "DESTROYED_VERIFIED", "checked": 14, "survivors": [],
            "retained": [{"kind": "final_snapshot", "name": SNAPSHOT, "code": "RETAINED"}]}
    assert snapshots(_finished("DESTROYED_VERIFIED", kept)) == [
        {"name": SNAPSHOT, "status": "RETAINED", "region": "us-east-1"}]
    discarded = {**{k: v for k, v in kept.items() if k != "retained"},
                 "discarded": [{"kind": "final_snapshot", "name": SNAPSHOT, "code": "DISCARDED"}]}
    assert snapshots(_finished("DESTROYED_VERIFIED", discarded)) == [
        {"name": SNAPSHOT, "status": "DISCARDED", "region": "us-east-1"}]
    # Nothing for a deployment, a malformed record or a name outside DavDeploy's.
    assert snapshots(_finished("APPLIED_HEALTHY", kept)) == []
    assert snapshots(_finished("DESTROYED_VERIFIED", "not a record")) == []
    foreign = {**kept, "retained": [{"kind": "final_snapshot", "name": "prod-db-final", "code": "RETAINED"}]}
    assert snapshots(_finished("DESTROYED_VERIFIED", foreign)) == []


def test_an_unknown_choice_is_refused_before_anything_is_queued():
    service = ProductService.__new__(ProductService)
    principal = SimpleNamespace(role="administrator", organization_id="org", subject="admin")
    with pytest.raises(ValueError, match="choice is invalid"):
        service.create_generated_plan_apply_run(principal, "artifact", "a" * 64, "k" * 16,
                                                database_final_snapshot="SKIP")
