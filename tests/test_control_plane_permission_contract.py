"""Protected control-plane applies: every recorded AWS call stays allowed by the apply role."""

from __future__ import annotations

import json

import pytest
from davdeploy.control_plane_permission_contract import (
    APPLY_ROLE_NAME,
    apply_role_allowed_actions,
    contract_gaps,
    load_contracts,
    observed_role_calls,
)
from davdeploy.nova_permission_contract import ObservedCall


def test_apply_role_policies_are_read_from_the_bootstrap_root():
    allowed = apply_role_allowed_actions()
    # One representative action from each of the three apply-role policies.
    assert {"ssm:PutParameter", "s3:PutBucketVersioning", "kms:CreateAlias"} <= set(allowed)


def test_every_recorded_protected_apply_call_is_still_allowed():
    allowed = apply_role_allowed_actions()
    contracts = load_contracts()
    assert contracts, "record at least one protected apply with scripts/control_plane_observed_permissions.py"
    assert [gap for contract in contracts for gap in contract_gaps(contract, allowed)] == []


def test_a_write_outside_the_apply_role_is_a_gap_but_reads_and_noted_grants_are_not():
    contract = {
        "name": "fixture",
        "calls": [
            {"action": "ec2:RunInstances", "via": "caller"},
            {"action": "ec2:DescribeInstances", "via": "caller"},
            {"action": "kms:Encrypt", "via": "lambda.amazonaws.com", "granted_by": "aws/lambda key policy"},
        ],
    }
    assert contract_gaps(contract, apply_role_allowed_actions()) == [
        "fixture: apply role does not allow ec2:RunInstances (via caller)"
    ]


def test_only_the_apply_role_sessions_are_recorded():
    def event(role, name, invoked_by=None):
        identity = {"arn": f"arn:aws:sts::654654474502:assumed-role/{role}/GitHubActions"}
        if invoked_by:
            identity["invokedBy"] = invoked_by
        return {"eventSource": "lambda.amazonaws.com", "eventName": name, "userIdentity": identity}

    calls = observed_role_calls([
        event(APPLY_ROLE_NAME, "UpdateFunctionCode20150331v2"),
        event("davdeploy-terraform-plan-github", "DeleteFunction20150331"),
        event(APPLY_ROLE_NAME, "GetFunction20150331v2", invoked_by="cloudformation.amazonaws.com"),
    ])
    assert calls == [
        ObservedCall("lambda:GetFunction", "cloudformation.amazonaws.com"),
        ObservedCall("lambda:UpdateFunctionCode", "caller"),
    ]


def test_contract_files_are_validated(tmp_path):
    (tmp_path / "x.json").write_text(json.dumps({"contract_version": 1, "name": "y", "calls": []}))
    with pytest.raises(ValueError, match="not a valid"):
        load_contracts(tmp_path)
