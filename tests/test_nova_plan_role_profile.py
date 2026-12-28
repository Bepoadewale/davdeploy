from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest
from davdeploy.nova_plan_access import PLAN_ROLE_READ_ACTIONS, plan_role_decrypt_statements
from davdeploy.nova_plan_role_profile import (
    DOMAIN_PLAN_READ_ACTIONS,
    IDENTITY_PLAN_READ_ACTIONS,
    NovaPlanRoleProfileError,
    build_nova_plan_role_inspection_policy,
    verify_nova_plan_role_profile,
)

ACCOUNT = "123456789012"
CONNECTION = "connection-1234"
ROLE_ARN = f"arn:aws:iam::{ACCOUNT}:role/davdeployPlan-{CONNECTION}"
BROKER_ARN = f"arn:aws:iam::{ACCOUNT}:role/davdeploy-api"
EXTERNAL_ID = "test-external-id"


def valid_role_document() -> dict:
    return {
        "Role": {
            "Arn": ROLE_ARN,
            "RoleName": f"davdeployPlan-{CONNECTION}",
            "Path": "/",
            "MaxSessionDuration": 3600,
            "Tags": [
                {"Key": "ManagedBy", "Value": "davdeploy"},
                {"Key": "ConnectionId", "Value": CONNECTION},
                {"Key": "Access", "Value": "nova-plan-only-read-v1"},
            ],
            "AssumeRolePolicyDocument": {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Principal": {"AWS": BROKER_ARN},
                        "Action": "sts:AssumeRole",
                        "Condition": {"StringEquals": {"sts:ExternalId": EXTERNAL_ID}},
                    }
                ],
            },
        },
        "PolicyDocument": {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": list(PLAN_ROLE_READ_ACTIONS),
                    "Resource": "*",
                },
                {
                    "Effect": "Deny",
                    "Action": "s3:*",
                    "Resource": "*",
                    "Condition": {"StringNotEquals": {"aws:ResourceAccount": ACCOUNT}},
                },
                {
                    "Effect": "Deny",
                    "NotAction": [*PLAN_ROLE_READ_ACTIONS, "kms:Decrypt"],
                    "Resource": "*",
                },
                *plan_role_decrypt_statements(),
            ],
        },
    }


class FakeIam:
    def __init__(self):
        self.document = valid_role_document()
        self.attached: list[dict] = []
        self.inline_names = ["davdeployNovaPlanReadOnlyProfile"]

    def get_role(self, *, RoleName):
        assert RoleName == f"davdeployPlan-{CONNECTION}"
        return {"Role": deepcopy(self.document["Role"])}

    def list_attached_role_policies(self, *, RoleName, **_kwargs):
        assert RoleName == f"davdeployPlan-{CONNECTION}"
        return {"AttachedPolicies": deepcopy(self.attached), "IsTruncated": False}

    def list_role_policies(self, *, RoleName, **_kwargs):
        assert RoleName == f"davdeployPlan-{CONNECTION}"
        return {"PolicyNames": list(self.inline_names), "IsTruncated": False}

    def get_role_policy(self, *, RoleName, PolicyName):
        assert RoleName == f"davdeployPlan-{CONNECTION}"
        assert PolicyName == "davdeployNovaPlanReadOnlyProfile"
        return {"PolicyDocument": deepcopy(self.document["PolicyDocument"])}


def verify(iam: FakeIam):
    return verify_nova_plan_role_profile(
        iam,
        role_arn=ROLE_ARN,
        connection_id=CONNECTION,
        account_id=ACCOUNT,
        broker_role_arn=BROKER_ARN,
        external_id=EXTERNAL_ID,
    )


def test_exact_plan_role_profile_verifies_and_returns_only_a_digest():
    result = verify(FakeIam())

    assert result.account_id == ACCOUNT
    assert result.role_arn == ROLE_ARN
    assert result.version == "nova-plan-role-profile.v12"
    assert len(result.sha256) == 64
    assert EXTERNAL_ID not in result.sha256


def test_inspection_policy_is_limited_to_one_role_and_read_actions():
    policy = build_nova_plan_role_inspection_policy(ROLE_ARN)

    assert policy["Statement"][0] == {
        "Effect": "Allow",
        "Action": [
            "iam:GetRole",
            "iam:GetRolePolicy",
            "iam:ListAttachedRolePolicies",
            "iam:ListRolePolicies",
        ],
        "Resource": ROLE_ARN,
    }
    assert policy["Statement"][1] == {
        "Effect": "Allow",
        "Action": "sts:GetCallerIdentity",
        "Resource": "*",
    }


@pytest.mark.parametrize(
    "mutation",
    [
        "wrong_external_id",
        "wrong_broker",
        "permission_boundary",
        "wrong_connection_tag",
        "extra_tag",
        "duplicate_tag",
        "extra_trust_statement",
        "wrong_session_duration",
        "extra_allow",
        "wrong_allow_resource",
        "missing_deny",
        "wrong_account_deny",
        "attached_policy",
        "extra_inline_policy",
        "wrong_role_arn",
    ],
)
def test_changed_role_profile_fails_closed(mutation):
    iam = FakeIam()
    if mutation == "wrong_external_id":
        iam.document["Role"]["AssumeRolePolicyDocument"]["Statement"][0]["Condition"][
            "StringEquals"
        ]["sts:ExternalId"] = "different"
    elif mutation == "wrong_broker":
        iam.document["Role"]["AssumeRolePolicyDocument"]["Statement"][0]["Principal"]["AWS"] = (
            "arn:aws:iam::123456789012:role/unexpected"
        )
    elif mutation == "permission_boundary":
        iam.document["Role"]["PermissionsBoundary"] = "arn:aws:iam::aws:policy/ReadOnlyAccess"
    elif mutation == "wrong_connection_tag":
        iam.document["Role"]["Tags"][1]["Value"] = "other-connection"
    elif mutation == "extra_tag":
        iam.document["Role"]["Tags"].append({"Key": "Extra", "Value": "unexpected"})
    elif mutation == "duplicate_tag":
        iam.document["Role"]["Tags"].append({"Key": "ManagedBy", "Value": "davdeploy"})
    elif mutation == "extra_trust_statement":
        iam.document["Role"]["AssumeRolePolicyDocument"]["Statement"].append(
            {"Effect": "Allow", "Principal": {"AWS": "*"}, "Action": "sts:AssumeRole"}
        )
    elif mutation == "wrong_session_duration":
        iam.document["Role"]["MaxSessionDuration"] = 43200
    elif mutation == "extra_allow":
        iam.document["PolicyDocument"]["Statement"][0]["Action"].append("s3:GetObject")
    elif mutation == "wrong_allow_resource":
        iam.document["PolicyDocument"]["Statement"][0]["Resource"] = "arn:aws:s3:::*"
    elif mutation == "missing_deny":
        iam.document["PolicyDocument"]["Statement"].pop()
    elif mutation == "wrong_account_deny":
        iam.document["PolicyDocument"]["Statement"][1]["Condition"]["StringNotEquals"][
            "aws:ResourceAccount"
        ] = "000000000000"
    elif mutation == "attached_policy":
        iam.attached = [{"PolicyArn": "arn:aws:iam::aws:policy/ReadOnlyAccess"}]
    elif mutation == "extra_inline_policy":
        iam.inline_names.append("unexpected")
    elif mutation == "wrong_role_arn":
        iam.document["Role"]["Arn"] = f"arn:aws:iam::{ACCOUNT}:role/davdeployPlan-other"

    with pytest.raises(NovaPlanRoleProfileError):
        verify(iam)


@pytest.mark.parametrize("mutate", [
    # Widen the decrypt allow beyond Lambda's managed key.
    lambda statements: statements[3]["Condition"].pop("ForAnyValue:StringEquals"),
    # Drop the deny on decrypts not made through Lambda.
    lambda statements: statements.pop(4) and statements.append(deepcopy(statements[3])),
])
def test_plan_role_decrypt_is_confined_to_lambda(mutate):
    iam = FakeIam()
    mutate(iam.document["PolicyDocument"]["Statement"])
    with pytest.raises(NovaPlanRoleProfileError):
        verify(iam)


def _with_actions(actions: list[str]) -> FakeIam:
    iam = FakeIam()
    statements = iam.document["PolicyDocument"]["Statement"]
    statements[0]["Action"] = list(actions)
    for statement in statements:
        if "NotAction" in statement:
            statement["NotAction"] = [*actions, "kms:Decrypt"]
    return iam


def test_a_connection_still_on_the_v3_role_keeps_its_verified_profile():
    from davdeploy.nova_plan_role_profile import (
        CACHE_PLAN_READ_ACTIONS,
        CONTAINER_PLAN_READ_ACTIONS,
        STATIC_SITE_PLAN_READ_ACTIONS,
        WORKER_PLAN_READ_ACTIONS,
    )

    previous = [action for action in PLAN_ROLE_READ_ACTIONS
                if action not in IDENTITY_PLAN_READ_ACTIONS | DOMAIN_PLAN_READ_ACTIONS | CONTAINER_PLAN_READ_ACTIONS | STATIC_SITE_PLAN_READ_ACTIONS
                | WORKER_PLAN_READ_ACTIONS | CACHE_PLAN_READ_ACTIONS]
    result = verify(_with_actions(previous))
    assert result.version == "nova-plan-role-profile.v3"
    assert result.sha256 != verify(FakeIam()).sha256


def test_a_role_with_only_part_of_the_container_reads_matches_no_profile():
    with pytest.raises(NovaPlanRoleProfileError):
        verify(_with_actions([action for action in PLAN_ROLE_READ_ACTIONS if action != "ecr:DescribeRepositories"]))


def test_the_customer_template_grants_exactly_the_current_profile():
    from pathlib import Path

    template = (Path(__file__).parents[1] / "infrastructure/cloudformation/customer-discovery-role.yaml").read_text()
    section = template.split("davdeployNovaPlanReadOnlyProfile", 1)[1].split("kms:Decrypt", 1)[0]
    granted = {line.strip()[2:] for line in section.splitlines()
               if line.strip().startswith("- ") and ":" in line and " " not in line.strip()[2:]}
    assert granted == set(PLAN_ROLE_READ_ACTIONS)


def test_a_connection_still_on_the_v4_role_keeps_its_container_profile():
    from davdeploy.nova_plan_role_profile import (
        CACHE_PLAN_READ_ACTIONS,
        STATIC_SITE_PLAN_READ_ACTIONS,
        WORKER_PLAN_READ_ACTIONS,
    )

    result = verify(_with_actions([a for a in PLAN_ROLE_READ_ACTIONS if a not in IDENTITY_PLAN_READ_ACTIONS | DOMAIN_PLAN_READ_ACTIONS | STATIC_SITE_PLAN_READ_ACTIONS
                                   | WORKER_PLAN_READ_ACTIONS | CACHE_PLAN_READ_ACTIONS]))
    assert result.version == "nova-plan-role-profile.v4"


def test_a_connection_still_on_the_v5_role_keeps_its_static_site_profile():
    from davdeploy.nova_plan_role_profile import CACHE_PLAN_READ_ACTIONS, WORKER_PLAN_READ_ACTIONS

    result = verify(_with_actions([a for a in PLAN_ROLE_READ_ACTIONS if a not in IDENTITY_PLAN_READ_ACTIONS | DOMAIN_PLAN_READ_ACTIONS | WORKER_PLAN_READ_ACTIONS | CACHE_PLAN_READ_ACTIONS]))
    assert result.version == "nova-plan-role-profile.v5"


def test_a_connection_still_on_the_v6_role_keeps_its_worker_profile():
    from davdeploy.nova_plan_role_profile import CACHE_PLAN_READ_ACTIONS

    result = verify(_with_actions([a for a in PLAN_ROLE_READ_ACTIONS if a not in IDENTITY_PLAN_READ_ACTIONS | DOMAIN_PLAN_READ_ACTIONS | CACHE_PLAN_READ_ACTIONS]))
    assert result.version == "nova-plan-role-profile.v6"


def test_a_connection_still_on_the_v7_role_keeps_its_cache_profile():
    result = verify(_with_actions([a for a in PLAN_ROLE_READ_ACTIONS if a not in IDENTITY_PLAN_READ_ACTIONS | DOMAIN_PLAN_READ_ACTIONS]))
    assert result.version == "nova-plan-role-profile.v7"


def test_the_worker_plan_session_reads_its_service_and_any_task_definition_only():
    import json as _json

    from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
    from davdeploy.nova_plan_access import build_nova_plan_access_policy

    fixture = Path(__file__).parent / "fixtures/container-worker/proposal.json"
    proposal = GeneratedDeploymentProposal.model_validate(_json.loads(fixture.read_text()))
    policy = build_nova_plan_access_policy(proposal, account_id="654654474502", region="us-east-1")
    statements = policy.document["Statement"]
    star = [item for item in statements if item.get("Effect") == "Allow" and item.get("Resource") == "*"
            and item.get("Action") == ["ecs:DescribeTaskDefinition"]]
    assert star
    resource_deny = next(item for item in statements if "NotResource" in item)
    assert "ecs:DescribeTaskDefinition" in resource_deny["NotAction"]
    assert any(arn.endswith(":service/default/davdeploy-c17534630b5dfcafebe9-worker")
               for arn in resource_deny["NotResource"])
    action_deny = next(item for item in statements if item.get("Effect") == "Deny" and "NotResource" not in item
                       and isinstance(item.get("NotAction"), list))
    assert not {"ecs:UpdateService", "ecs:RegisterTaskDefinition"} & set(action_deny["NotAction"])


def test_a_connection_still_on_the_v11_role_keeps_its_custom_domain_profile():
    result = verify(_with_actions([a for a in PLAN_ROLE_READ_ACTIONS if a not in IDENTITY_PLAN_READ_ACTIONS]))
    assert result.version == "nova-plan-role-profile.v11"
