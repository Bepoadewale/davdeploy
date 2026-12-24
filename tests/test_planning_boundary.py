"""ADR-015: approval opens only with isolated state and a plan-scoped apply policy."""

import hashlib
import json

from davdeploy.generated_plan_artifacts import planning_boundary
from davdeploy.nova_apply_access import NOVA_APPLY_ACCESS_POLICY_VERSION

POLICY = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": "sqs:*", "Resource": "x"}]}


def ready(**overrides):
    encoded = json.dumps(POLICY, sort_keys=True, separators=(",", ":")).encode()
    access = {
        "status": "READY",
        "version": NOVA_APPLY_ACCESS_POLICY_VERSION,
        "session_policy_sha256": hashlib.sha256(encoded).hexdigest(),
        "session_policy": POLICY,
    }
    access.update(overrides)
    return access


def test_isolated_state_with_ready_apply_access_opens_the_boundary():
    assert planning_boundary(remote_state_isolated=True, apply_access=ready()) == {
        "mode": "TENANT_ISOLATED_HTTP_STATE", "approval_allowed": True, "execution_allowed": True,
    }


def test_boundary_stays_closed_without_isolated_state_or_trustworthy_apply_access():
    closed = [
        planning_boundary(remote_state_isolated=False, apply_access=ready()),
        planning_boundary(remote_state_isolated=True),
        planning_boundary(remote_state_isolated=True, apply_access=ready(status="UNAVAILABLE")),
        planning_boundary(remote_state_isolated=True, apply_access=ready(version="nova-apply-plan-scope.v2")),
        planning_boundary(remote_state_isolated=True, apply_access=ready(session_policy_sha256="0" * 64)),
        planning_boundary(remote_state_isolated=True, apply_access=ready(session_policy={"Statement": [{"x": "y" * 3000}]})),
    ]
    assert all(not b["approval_allowed"] and not b["execution_allowed"] for b in closed)
    assert closed[0]["mode"] == "INITIAL_PLAN_NO_REMOTE_STATE"
