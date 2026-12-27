"""Gate 5 health credentials: one applied API, confirmed to be the tenant's."""

from __future__ import annotations

import json

import pytest
from botocore.exceptions import ClientError
from davdeploy import runner_credentials
from davdeploy.domain import NovaApplyCredentialRequest
from davdeploy.nova_apply_access import (
    BlueprintApplyScope,
    NovaApplyAccessPolicyError,
    blueprint_apply_access_policy,
    blueprint_health_session_policy,
)

ACCOUNT = "123456789012"
TAG = "sha256:" + "c" * 64


def approved(region="us-east-1"):
    return blueprint_apply_access_policy(
        account_id=ACCOUNT, region=region, scope=BlueprintApplyScope(name_suffix="b" * 20, project_tag=TAG)
    ).document


def test_health_session_invokes_only_the_one_api_and_reads_it_only_if_tagged_for_the_tenant():
    document, digest = blueprint_health_session_policy(approved("eu-west-1"), account_id=ACCOUNT, api_id="abcde12345")
    assert document["Statement"] == [
        {"Effect": "Allow", "Action": "execute-api:Invoke",
         "Resource": f"arn:aws:execute-api:eu-west-1:{ACCOUNT}:abcde12345/*"},
        {"Effect": "Allow", "Action": "apigateway:GET", "Resource": "arn:aws:apigateway:eu-west-1::/apis/abcde12345",
         "Condition": {"StringEquals": {"aws:ResourceTag/DavDeployProject": TAG}}},
        {"Effect": "Allow", "Action": "sts:GetCallerIdentity", "Resource": "*"},
    ]
    # Broker and runner derive it independently from the same approved scope.
    assert blueprint_health_session_policy(approved("eu-west-1"), account_id=ACCOUNT, api_id="abcde12345")[1] == digest
    assert len(json.dumps(document, separators=(",", ":"))) < 2048


@pytest.mark.parametrize("api_id", ["", "ABCDE12345", "abcde1234", "abcde12345/*", "*"])
def test_health_session_refuses_anything_but_one_api_id(api_id):
    with pytest.raises(NovaApplyAccessPolicyError):
        blueprint_health_session_policy(approved(), account_id=ACCOUNT, api_id=api_id)


def test_health_session_needs_a_tenant_tagged_blueprint_scope():
    with pytest.raises(NovaApplyAccessPolicyError):
        blueprint_health_session_policy({"Statement": []}, account_id=ACCOUNT, api_id="abcde12345")


def test_health_request_names_exactly_one_api():
    assert NovaApplyCredentialRequest(run_id="0" * 36).purpose == "apply"
    assert NovaApplyCredentialRequest(run_id="0" * 36, purpose="health", api_id="abcde12345").api_id == "abcde12345"
    with pytest.raises(ValueError):
        NovaApplyCredentialRequest(run_id="0" * 36, purpose="health")
    with pytest.raises(ValueError):
        NovaApplyCredentialRequest(run_id="0" * 36, api_id="abcde12345")


class _Session:
    def __init__(self, answer):
        self.answer = answer

    def client(self, name, **_kwargs):
        assert name == "apigatewayv2"

        def get_api(ApiId):
            if isinstance(self.answer, Exception):
                raise self.answer
            return {**self.answer, "ApiId": ApiId}

        return type("Client", (), {"get_api": staticmethod(get_api)})


def test_broker_confirms_a_relational_tenants_api_from_the_shared_api_and_network_statement():
    relational = blueprint_apply_access_policy(
        account_id=ACCOUNT, region="us-east-1",
        scope=BlueprintApplyScope(name_suffix="b" * 20, project_tag=TAG, relational=True),
    ).document
    assert any(item.get("Action") == ["apigateway:*", "ec2:*"] for item in relational["Statement"])
    health = NovaApplyCredentialRequest(run_id="0" * 36, purpose="health", api_id="abcde12345")
    runner_credentials._require_tenant_api(health, _Session({"Tags": {"DavDeployProject": TAG}}), "us-east-1", relational)
    with pytest.raises(ValueError):
        runner_credentials._require_tenant_api(
            health, _Session({"Tags": {"DavDeployProject": "sha256:" + "d" * 64}}), "us-east-1", relational)
    # No tagged API statement at all is a refusal, never a crash.
    with pytest.raises(ValueError):
        runner_credentials._require_tenant_api(health, _Session({"Tags": {}}), "us-east-1", {"Statement": []})


def test_broker_confirms_the_api_is_the_tenants_with_the_health_session_itself():
    health = NovaApplyCredentialRequest(run_id="0" * 36, purpose="health", api_id="abcde12345")
    runner_credentials._require_tenant_api(health, _Session({"Tags": {"DavDeployProject": TAG}}), "us-east-1", approved())
    for answer in ({"Tags": {"DavDeployProject": "sha256:" + "d" * 64}}, {"Tags": {}},
                   ClientError({"Error": {"Code": "AccessDeniedException"}}, "GetApi")):
        with pytest.raises(ValueError):
            runner_credentials._require_tenant_api(health, _Session(answer), "us-east-1", approved())


def test_only_the_apply_session_runs_the_role_profile_simulations(monkeypatch):
    calls = []

    class Discovery:
        def verify_apply_role(self, connection_id, role_arn, external_id, region, session_policy):
            calls.append(role_arn)
            return type("Profile", (), {"account_id": ACCOUNT, "role_arn": role_arn})()

    monkeypatch.setattr(runner_credentials, "StsAwsDiscovery", Discovery)
    role = f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-connection-1"
    kwargs = {"connection_id": "connection-1", "role_arn": role, "external_id": "x", "account_id": ACCOUNT,
              "region": "us-east-1", "session_policy": approved()}
    health = NovaApplyCredentialRequest(run_id="0" * 36, purpose="health", api_id="abcde12345")
    runner_credentials._verify_apply_role_profile(health, **kwargs)
    assert calls == []
    runner_credentials._verify_apply_role_profile(NovaApplyCredentialRequest(run_id="0" * 36), **kwargs)
    assert calls == [role]
    with pytest.raises(PermissionError):
        runner_credentials._verify_apply_role_profile(
            NovaApplyCredentialRequest(run_id="0" * 36), **{**kwargs, "account_id": "999999999999"})


def test_a_refused_broker_call_logs_its_stage_and_aws_code_only(caplog):
    health = NovaApplyCredentialRequest(run_id="0" * 36, purpose="health", api_id="abcde12345")
    error = ClientError({"Error": {"Code": "AccessDeniedException", "Message": "User arn:aws:sts::1:x secret"}}, "GetApi")
    with caplog.at_level("WARNING", logger="davdeploy.nova_apply_broker"):
        runner_credentials._log_refusal(health, "run-1", "tenant-api", error)
        runner_credentials._log_refusal(health, "run-1", "assume-role", ValueError("arn:aws:iam::1:role/x"))
    first, second = (record.getMessage() for record in caplog.records)
    assert first == ("nova apply credentials refused: run=run-1 purpose=health stage=tenant-api "
                     "error=ClientError aws_code=AccessDeniedException")
    assert second.endswith("stage=assume-role error=ValueError aws_code=-")
    assert "arn:" not in first + second and "secret" not in first


def test_every_apply_role_session_the_broker_names_is_allowed_by_its_own_policy():
    """A customer role in another account is assumed only if the broker's identity policy allows the session name too."""
    import fnmatch
    import re
    from pathlib import Path

    terraform = Path("infrastructure/terraform/serverless-control-plane/main.tf").read_text(encoding="utf-8")
    block = terraform.split('Resource = "arn:aws:iam::*:role/davdeployNovaApply-*"', 1)[1].split("}] : []", 1)[0]
    allowed = re.findall(r'"(davdeploy-[a-z-]+\*)"', block)
    policy = approved()
    encoded = json.dumps(policy, sort_keys=True, separators=(",", ":")).encode()
    names = [
        runner_credentials._credential_session(
            NovaApplyCredentialRequest(run_id="0" * 36, **extra), "run-1", policy, encoded, ACCOUNT, "v", "sha"
        )[0]
        for extra in ({}, {"purpose": "health", "api_id": "abcde12345"})
    ] + ["davdeploy-apply-verify-connecti"]
    for name in names:
        assert any(fnmatch.fnmatchcase(name, pattern) for pattern in allowed), (name, allowed)
