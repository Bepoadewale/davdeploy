from __future__ import annotations

import json
import re
from copy import deepcopy
from pathlib import Path
from urllib.parse import unquote

import pytest
from davdeploy.nova_apply_access import (
    APPLY_ROLE_ACCESS_TAG,
    APPLY_ROLE_POLICY_NAME,
    build_nova_apply_access_policy,
    build_nova_apply_container_policy,
    build_nova_apply_kubernetes_policy,
    build_nova_apply_role_policy,
    build_nova_apply_secrets_policy,
    build_nova_apply_spend_policy,
    build_nova_apply_vm_policy,
)
from davdeploy.nova_apply_role_profile import (
    NovaApplyRoleOutdatedError,
    NovaApplyRoleProfileError,
    verify_nova_apply_role_profile,
)

ACCOUNT = "123456789012"
CONNECTION = "connection-123"
ROLE_ARN = f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-{CONNECTION}"
BROKER_ARN = f"arn:aws:iam::{ACCOUNT}:role/davdeploy-api"
EXTERNAL_ID = "customer-external-id"


def plan_scope():
    return build_nova_apply_access_policy(
        {
            "resource_changes": [
                {
                    "mode": "managed",
                    "type": "aws_dynamodb_table",
                    "address": "aws_dynamodb_table.example",
                    "change": {
                        "actions": ["create"],
                        "before": None,
                        "after": {"name": "pilot-table"},
                    },
                }
            ]
        },
        account_id=ACCOUNT,
        region="us-east-1",
    ).document


class FakeIam:
    def __init__(self):
        self.role = {
            "Arn": ROLE_ARN,
            "RoleName": f"davdeployNovaApply-{CONNECTION}",
            "Path": "/",
            "MaxSessionDuration": 3600,
            "PermissionsBoundary": None,
            "Tags": [
                {"Key": "ManagedBy", "Value": "davdeploy"},
                {"Key": "ConnectionId", "Value": CONNECTION},
                {"Key": "Access", "Value": APPLY_ROLE_ACCESS_TAG},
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
        }
        self.policy = build_nova_apply_role_policy(ROLE_ARN)

    def get_role(self, *, RoleName):
        assert RoleName == f"davdeployNovaApply-{CONNECTION}"
        return {"Role": self.role}

    def list_attached_role_policies(self, *, RoleName, **_kwargs):
        assert RoleName == f"davdeployNovaApply-{CONNECTION}"
        return {"AttachedPolicies": [{"PolicyName": f"davdeployNovaApplyContainers-{CONNECTION}"},
                                     {"PolicyName": f"davdeployNovaApplyVms-{CONNECTION}"},
                                     {"PolicyName": f"davdeployNovaApplyKubernetes-{CONNECTION}"},
                                     {"PolicyName": f"davdeployNovaApplySpend-{CONNECTION}"},
                                     {"PolicyName": f"davdeployNovaApplySecrets-{CONNECTION}"}],
                "IsTruncated": False}

    container_policy = None
    vm_policy = None

    def get_policy(self, *, PolicyArn):
        assert PolicyArn in {f"arn:aws:iam::{ACCOUNT}:policy/davdeployNovaApplyContainers-{CONNECTION}",
                             f"arn:aws:iam::{ACCOUNT}:policy/davdeployNovaApplyVms-{CONNECTION}",
                             f"arn:aws:iam::{ACCOUNT}:policy/davdeployNovaApplyKubernetes-{CONNECTION}",
                             f"arn:aws:iam::{ACCOUNT}:policy/davdeployNovaApplySpend-{CONNECTION}",
                             f"arn:aws:iam::{ACCOUNT}:policy/davdeployNovaApplySecrets-{CONNECTION}"}
        return {"Policy": {"DefaultVersionId": "v3"}}

    def get_policy_version(self, *, PolicyArn, VersionId):
        assert VersionId == "v3"
        if PolicyArn.endswith(f"davdeployNovaApplySpend-{CONNECTION}"):
            document = build_nova_apply_spend_policy(ROLE_ARN)
        elif PolicyArn.endswith(f"davdeployNovaApplySecrets-{CONNECTION}"):
            document = build_nova_apply_secrets_policy(ROLE_ARN)
        elif PolicyArn.endswith(f"davdeployNovaApplyKubernetes-{CONNECTION}"):
            document = build_nova_apply_kubernetes_policy(ROLE_ARN)
        elif PolicyArn.endswith(f"davdeployNovaApplyVms-{CONNECTION}"):
            document = self.vm_policy or build_nova_apply_vm_policy(ROLE_ARN)
        else:
            document = self.container_policy or build_nova_apply_container_policy(ROLE_ARN)
        return {"PolicyVersion": {"Document": document}}

    def list_role_policies(self, *, RoleName, **_kwargs):
        assert RoleName == f"davdeployNovaApply-{CONNECTION}"
        return {"PolicyNames": [APPLY_ROLE_POLICY_NAME], "IsTruncated": False}

    def get_role_policy(self, *, RoleName, PolicyName):
        assert RoleName == f"davdeployNovaApply-{CONNECTION}"
        assert PolicyName == APPLY_ROLE_POLICY_NAME
        return {"PolicyDocument": self.policy}

    expected_session_policy = None

    def simulate_principal_policy(self, **request):
        assert request["PolicySourceArn"] == ROLE_ARN
        assert request["PermissionsBoundaryPolicyInputList"] == [
            json.dumps(self.expected_session_policy or plan_scope(), sort_keys=True, separators=(",", ":"))
        ]
        resource = request["ResourceArns"][0]
        return {
            "EvaluationResults": [
                {
                    "EvalActionName": action,
                    "EvalResourceName": resource,
                    "EvalDecision": "allowed",
                }
                for action in request["ActionNames"]
            ],
            "IsTruncated": False,
        }


def verify(iam):
    return verify_nova_apply_role_profile(
        iam,
        account_id=ACCOUNT,
        connection_id=CONNECTION,
        broker_role_arn=BROKER_ARN,
        external_id=EXTERNAL_ID,
        session_policy=plan_scope(),
    )


def test_apply_role_profile_accepts_exact_trust_tags_and_fixed_permission_ceiling():
    profile = verify(FakeIam())

    assert profile.account_id == ACCOUNT
    assert profile.role_arn == ROLE_ARN
    assert profile.version == "nova-apply-role-profile.v37"
    assert len(profile.sha256) == 64
    assert profile.simulated_action_resource_pairs == 7  # DynamoDB create reads PITR and TTL
    assert EXTERNAL_ID not in profile.sha256


@pytest.mark.parametrize(
    "mutation",
    [
        lambda iam: iam.role.update(PermissionsBoundary={"PermissionsBoundaryArn": "arn:aws:iam::123456789012:policy/boundary"}),
        lambda iam: iam.role["Tags"].append({"Key": "Extra", "Value": "unexpected"}),
        lambda iam: iam.role["AssumeRolePolicyDocument"]["Statement"][0]["Principal"].update(AWS="arn:aws:iam::123456789012:role/other"),
        lambda iam: iam.policy["Statement"].append({"Effect": "Allow", "Action": "s3:*", "Resource": "*"}),
    ],
)
def test_apply_role_profile_rejects_role_drift(mutation):
    iam = FakeIam()
    iam.policy = deepcopy(iam.policy)
    mutation(iam)

    with pytest.raises(NovaApplyRoleProfileError):
        verify(iam)


def test_apply_role_profile_rejects_an_edited_virtual_machine_ceiling():
    iam = FakeIam()
    edited = build_nova_apply_vm_policy(ROLE_ARN)
    edited["Statement"] = [item for item in edited["Statement"] if item["Effect"] == "Allow"]
    iam.vm_policy = edited

    with pytest.raises(NovaApplyRoleProfileError, match="virtual machine policy differs"):
        verify(iam)


def test_apply_role_profile_rejects_unexpected_managed_policies():
    iam = FakeIam()
    iam.list_attached_role_policies = lambda **_kwargs: {
        "AttachedPolicies": [{"PolicyName": "AdministratorAccess"}],
        "IsTruncated": False,
    }

    with pytest.raises(NovaApplyRoleProfileError, match="managed policies differ"):
        verify(iam)


def test_customer_role_template_matches_the_broker_policy_ceiling():
    template = (
        Path(__file__).resolve().parents[1]
        / "infrastructure/cloudformation/customer-nova-apply-role.yaml"
    ).read_text()
    not_action = template.split("NotAction:\n", 1)[1].split('Resource: "*"', 1)[0]
    template_actions = set(re.findall(r"^\s+- ['\"]?([a-z][a-z0-9*-]*:[A-Za-z*]+)['\"]?$", not_action, re.MULTILINE))
    expected_actions = set(
        next(
            statement["NotAction"]
            for statement in build_nova_apply_role_policy(ROLE_ARN)["Statement"]
            if statement.get("Effect") == "Deny" and "NotAction" in statement
        )
    )

    assert template_actions == expected_actions


def test_apply_role_profile_fails_closed_when_plan_permission_is_denied():
    from davdeploy.nova_apply_role_profile import NovaApplyPermissionGapError

    iam = FakeIam()
    denied: set[str] = set()

    def simulate(**request):
        if not denied:
            denied.add(request["ActionNames"][0])
        return {
            "EvaluationResults": [
                {
                    "EvalActionName": action,
                    "EvalResourceName": request["ResourceArns"][0],
                    "EvalDecision": "implicitDeny" if action in denied else "allowed",
                }
                for action in request["ActionNames"]
            ],
            "IsTruncated": False,
        }

    iam.simulate_principal_policy = simulate

    with pytest.raises(NovaApplyPermissionGapError, match="exact approved plan scope") as caught:
        verify(iam)
    assert caught.value.missing
    assert {gap["action"] for gap in caught.value.missing} == denied
    assert all(gap["decision"] == "implicitDeny" and gap["resource"] for gap in caught.value.missing)


def test_apply_role_profile_reports_every_denied_action_in_one_pass():
    from davdeploy.nova_apply_role_profile import NovaApplyPermissionGapError

    iam = FakeIam()
    iam.simulate_principal_policy = lambda **request: {
        "EvaluationResults": [
            {"EvalActionName": action, "EvalResourceName": request["ResourceArns"][0],
             "EvalDecision": "explicitDeny"}
            for action in request["ActionNames"]
        ],
        "IsTruncated": False,
    }
    with pytest.raises(NovaApplyPermissionGapError) as caught:
        verify(iam)
    assert len(caught.value.missing) > 1
    assert caught.value.missing == sorted(caught.value.missing, key=lambda g: (g["action"], g["resource"]))


def test_outdated_role_policy_names_the_actions_one_stack_update_adds():
    from davdeploy.nova_apply_role_profile import NovaApplyRoleOutdatedError

    iam = FakeIam()
    original = iam.get_role_policy

    def older(**request):
        response = original(**request)
        document = json.loads(json.dumps(response["PolicyDocument"])) if isinstance(
            response["PolicyDocument"], dict) else json.loads(unquote(response["PolicyDocument"]))
        document["Statement"] = [
            statement for statement in document["Statement"]
            if not str(statement.get("Action", "")).startswith("iam:CreateServiceLinkedRole")
        ]
        return {**response, "PolicyDocument": document}

    iam.get_role_policy = older
    with pytest.raises(NovaApplyRoleOutdatedError) as caught:
        verify(iam)
    assert caught.value.missing_actions == ["iam:CreateServiceLinkedRole"]


def test_apply_role_profile_fails_closed_when_simulation_is_unavailable():
    iam = FakeIam()
    iam.simulate_principal_policy = None

    with pytest.raises(NovaApplyRoleProfileError, match="simulation is unavailable"):
        verify(iam)


def test_apply_role_profile_fails_closed_when_simulation_has_missing_context():
    iam = FakeIam()
    iam.simulate_principal_policy = lambda **request: {
        "EvaluationResults": [
            {
                "EvalActionName": action,
                "EvalResourceName": request["ResourceArns"][0],
                "EvalDecision": "allowed",
                "MissingContextValues": ["aws:ResourceAccount"],
            }
            for action in request["ActionNames"]
        ],
        "IsTruncated": False,
    }

    with pytest.raises(NovaApplyRoleProfileError, match="exact approved plan scope"):
        verify(iam)


def test_apply_role_profile_rejects_wildcard_plan_scope_before_simulation():
    iam = FakeIam()
    unsafe_policy = {
        "Version": "2012-10-17",
        "Statement": [{"Effect": "Allow", "Action": "dynamodb:*", "Resource": "*"}],
    }

    with pytest.raises(NovaApplyRoleProfileError, match="action scope is invalid"):
        verify_nova_apply_role_profile(
            iam,
            account_id=ACCOUNT,
            connection_id=CONNECTION,
            broker_role_arn=BROKER_ARN,
            external_id=EXTERNAL_ID,
            session_policy=unsafe_policy,
        )


def test_customer_role_template_is_rendered_from_the_policy_builders():
    """The broker verifies the deployed policy byte for byte, so the template is generated."""
    import importlib.util

    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "render_customer_nova_apply_role", root / "scripts/render_customer_nova_apply_role.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    template = (root / "infrastructure/cloudformation/customer-nova-apply-role.yaml").read_text()
    assert template == module.render()
    assert "111122223333" not in template and "ConnectionIdToken" not in template


def test_blueprint_prefix_scope_simulates_concrete_ceiling_actions_with_conditions():
    from davdeploy.nova_apply_access import BlueprintApplyScope, _blueprint_scope_policy

    scope = BlueprintApplyScope("a" * 20, "sha256:" + "b" * 64)
    policy = _blueprint_scope_policy(account_id=ACCOUNT, region="us-east-1", scope=scope)
    iam = FakeIam()
    iam.expected_session_policy = policy
    requests = []
    original = iam.simulate_principal_policy

    def recording(**request):
        requests.append(request)
        return original(**request)

    iam.simulate_principal_policy = recording
    profile = verify_nova_apply_role_profile(
        iam, account_id=ACCOUNT, connection_id=CONNECTION, broker_role_arn=BROKER_ARN,
        external_id=EXTERNAL_ID, session_policy=policy,
    )
    by_resource = {request["ResourceArns"][0]: request for request in requests}
    role_probe = f"arn:aws:iam::{ACCOUNT}:role/davdeploy-{'a' * 20}-probe"
    assert "iam:CreateRole" in by_resource[role_probe]["ActionNames"]
    contexts = {
        entry["ContextKeyName"]: entry["ContextKeyValues"][0]
        for entry in by_resource[role_probe]["ContextEntries"]
    }
    assert contexts["iam:PermissionsBoundary"] == (
        f"arn:aws:iam::{ACCOUNT}:policy/davdeployNovaWorkloadBoundary-{CONNECTION}"
    )
    mapping = next(arn for arn in by_resource if "event-source-mapping" in arn)
    assert by_resource[mapping]["ContextEntries"][0]["ContextKeyName"] == "lambda:FunctionArn"
    assert all("*" not in action for request in requests for action in request["ActionNames"])
    # Only actions without resource-level permissions are simulated against
    # "*": the mapping create and the get of a deleted mapping (under the
    # tenant's function-prefix condition), the read-only listings, and the
    # managed-key calls made via DynamoDB.
    star = [request for request in requests if request["ResourceArns"] == ["*"]]
    assert [request["ActionNames"] for request in star] == [
        [
            "lambda:CreateEventSourceMapping", "lambda:GetEventSourceMapping",
            "logs:DescribeLogGroups", "sts:GetCallerIdentity",
        ]
    ]
    # The managed-key calls are probed on an in-region key (the regional deny
    # would refuse them on "*"), with DynamoDB as the calling service.
    keys = sorted(arn for arn in by_resource if arn.startswith("arn:aws:kms:"))
    assert len(keys) == 3
    assert all(re.fullmatch(rf"arn:aws:kms:[a-z0-9-]+:{ACCOUNT}:key/[0-9a-f-]{{36}}", key) for key in keys)
    via_key, direct_key, lambda_key = keys
    assert by_resource[lambda_key]["ActionNames"] == ["kms:Decrypt", "kms:Encrypt"]
    lambda_context = {e["ContextKeyName"]: e for e in by_resource[lambda_key]["ContextEntries"]}
    assert lambda_context["kms:ResourceAliases"]["ContextKeyValues"] == ["alias/aws/lambda"]
    assert re.fullmatch(r"lambda\.[a-z0-9-]+\.amazonaws\.com", lambda_context["kms:ViaService"]["ContextKeyValues"][0])
    assert by_resource[via_key]["ActionNames"] == ["kms:CreateGrant", "kms:DescribeKey"]
    (via,) = by_resource[via_key]["ContextEntries"]
    assert via["ContextKeyName"] == "kms:ViaService"
    assert re.fullmatch(r"dynamodb\.[a-z0-9-]+\.amazonaws\.com", via["ContextKeyValues"][0])
    # The provider reads the managed key directly: no calling service, alias-bound.
    assert by_resource[direct_key]["ActionNames"] == ["kms:DescribeKey"]
    assert by_resource[direct_key]["ContextEntries"] == [{
        "ContextKeyName": "kms:ResourceAliases", "ContextKeyValues": ["alias/aws/dynamodb"],
        "ContextKeyType": "stringList",
    }]
    stages = next(arn for arn in by_resource if arn.endswith("/stages"))
    assert by_resource[stages]["ActionNames"] == ["apigateway:TagResource", "apigateway:UntagResource"]
    slr = f"arn:aws:iam::{ACCOUNT}:role/aws-service-role/ops.apigateway.amazonaws.com/AWSServiceRoleForAPIGateway"
    assert by_resource[slr]["ActionNames"] == ["iam:CreateServiceLinkedRole"]
    assert by_resource[slr]["ContextEntries"] == [{
        "ContextKeyName": "iam:AWSServiceName", "ContextKeyValues": ["ops.apigateway.amazonaws.com"],
        "ContextKeyType": "string",
    }]
    star_context = {entry["ContextKeyName"]: entry["ContextKeyValues"][0] for entry in star[0]["ContextEntries"]}
    assert set(star_context) == {"lambda:FunctionArn"}
    assert re.fullmatch(
        r"arn:aws:lambda:[a-z0-9-]+:\d{12}:function:davdeploy-[a-f0-9]{20}-probe",
        star_context["lambda:FunctionArn"],
    )
    assert all("*" not in request["ResourceArns"][0] for request in requests if request not in star)
    assert profile.simulated_action_resource_pairs > 50


def test_role_ceiling_bounds_workload_iam_by_prefix_boundary_and_lambda():
    policy = build_nova_apply_role_policy(ROLE_ARN)
    iam_statements = [s for s in policy["Statement"] if any(
        str(action).startswith("iam:") for action in ([s.get("Action")] if isinstance(s.get("Action"), str) else s.get("Action") or [])
    ) and s["Effect"] == "Allow"]
    create = next(s for s in iam_statements if "iam:CreateRole" in s["Action"])
    assert create["Resource"] == f"arn:aws:iam::{ACCOUNT}:role/davdeploy-*"
    assert create["Condition"] == {"StringEquals": {
        "iam:PermissionsBoundary": f"arn:aws:iam::{ACCOUNT}:policy/davdeployNovaWorkloadBoundary-{CONNECTION}"}}
    passing = next(s for s in iam_statements if s["Action"] == "iam:PassRole")
    assert passing["Condition"] == {"StringEquals": {"iam:PassedToService": "lambda.amazonaws.com"}}
    assert not any("iam:PutRolePermissionsBoundary" in str(s) or "iam:DeleteRolePermissionsBoundary" in str(s)
                   for s in policy["Statement"] if s["Effect"] == "Allow")


def _container_scope():
    from davdeploy.nova_apply_access import BlueprintApplyScope, blueprint_apply_access_policy

    return blueprint_apply_access_policy(
        account_id=ACCOUNT, region="us-east-1",
        scope=BlueprintApplyScope(name_suffix="a" * 20, project_tag="sha256:" + "b" * 64, container=True),
    ).document


def test_an_edited_container_policy_is_outdated_and_names_what_it_lost():
    from davdeploy.nova_apply_role_profile import NovaApplyRoleOutdatedError

    iam = FakeIam()
    edited = build_nova_apply_container_policy(ROLE_ARN)
    edited["Statement"] = edited["Statement"][1:]
    iam.container_policy = edited

    with pytest.raises(NovaApplyRoleOutdatedError, match="container policy differs") as raised:
        verify(iam)
    assert "ecr:PutImage" in raised.value.missing_actions


def test_a_container_session_is_probed_at_its_tenant_service_repository_and_stack_roles():
    session = _container_scope()
    iam = FakeIam()
    iam.expected_session_policy = session
    probed: dict[str, set[str]] = {}
    simulate = iam.simulate_principal_policy

    def record(**request):
        probed.setdefault(request["ResourceArns"][0], set()).update(request["ActionNames"])
        return simulate(**request)

    iam.simulate_principal_policy = record
    verify_nova_apply_role_profile(
        iam, account_id=ACCOUNT, connection_id=CONNECTION, broker_role_arn=BROKER_ARN,
        external_id=EXTERNAL_ID, session_policy=session,
    )

    prefix = "davdeploy-" + "a" * 20
    assert "ecs:CreateExpressGatewayService" in probed[f"arn:aws:ecs:us-east-1:{ACCOUNT}:service/default/{prefix}"]
    assert "ecr:PutImage" in probed[f"arn:aws:ecr:us-east-1:{ACCOUNT}:repository/{prefix}-app"]
    assert probed[f"arn:aws:iam::{ACCOUNT}:role/davdeployEcsTaskExecution-{CONNECTION}"] == {"iam:PassRole"}
    assert probed[f"arn:aws:iam::{ACCOUNT}:role/davdeployEcsInfrastructure-{CONNECTION}"] == {"iam:PassRole"}
    assert "ec2:CreateInternetGateway" in probed[
        f"arn:aws:ec2:us-east-1:{ACCOUNT}:internet-gateway/internet-gateway-probe"
    ]


def test_a_widened_container_session_is_not_probed_as_one():
    session = _container_scope()
    session["Statement"][0]["Resource"] = [*session["Statement"][0]["Resource"], "*"]
    iam = FakeIam()
    iam.expected_session_policy = session

    with pytest.raises(NovaApplyRoleProfileError, match="scope is invalid"):
        verify_nova_apply_role_profile(
            iam, account_id=ACCOUNT, connection_id=CONNECTION, broker_role_arn=BROKER_ARN,
            external_id=EXTERNAL_ID, session_policy=session,
        )


@pytest.mark.parametrize("build", [build_nova_apply_role_policy, build_nova_apply_container_policy,
                                   build_nova_apply_vm_policy, build_nova_apply_kubernetes_policy,
                                   build_nova_apply_spend_policy, build_nova_apply_secrets_policy])
def test_role_ceilings_fit_iam_and_name_every_service_exactly(build):
    longest = "arn:aws:iam::123456789012:role/davdeployNovaApply-" + "a" * 40
    document = build(longest)
    limit = 10_240 if build is build_nova_apply_role_policy else 6_144
    assert len(json.dumps(document, separators=(",", ":"))) <= limit
    for statement in document["Statement"]:
        actions = statement.get("Action") or statement.get("NotAction")
        for action in [actions] if isinstance(actions, str) else actions:
            # IAM rejects "Action vendors ... must not contain wildcards".
            assert "*" not in action.split(":", 1)[0], action


def test_inspection_credentials_read_both_managed_ceilings_the_profile_verifies():
    """A hosted VM preflight was UNVERIFIABLE: "virtual machine policy is unavailable"."""
    from davdeploy.nova_apply_access import build_nova_apply_role_inspection_policy

    inspection = build_nova_apply_role_inspection_policy(ROLE_ARN)
    readable = {
        resource
        for statement in inspection["Statement"]
        if "iam:GetPolicyVersion" in statement["Action"]
        for resource in ([statement["Resource"]] if isinstance(statement["Resource"], str) else statement["Resource"])
    }
    assert readable >= {
        f"arn:aws:iam::{ACCOUNT}:policy/davdeployNovaApplyContainers-{CONNECTION}",
        f"arn:aws:iam::{ACCOUNT}:policy/davdeployNovaApplyVms-{CONNECTION}",
    }


def test_a_role_without_the_spend_alerts_policy_is_outdated():
    """Spend alerts are in the deploy role's stack: an earlier stack is one update away."""
    iam = FakeIam()
    listed = iam.list_attached_role_policies(RoleName=f"davdeployNovaApply-{CONNECTION}")
    iam.list_attached_role_policies = lambda **_: {
        "AttachedPolicies": [item for item in listed["AttachedPolicies"]
                             if not item["PolicyName"].startswith("davdeployNovaApplySpend-")],
        "IsTruncated": False}
    with pytest.raises(NovaApplyRoleOutdatedError, match="managed policies differ"):
        verify_nova_apply_role_profile(
            iam, account_id=ACCOUNT, connection_id=CONNECTION, broker_role_arn=BROKER_ARN,
            external_id=EXTERNAL_ID, session_policy=plan_scope(),
        )



def test_preflight_simulations_run_at_once_and_report_in_resource_order():
    """A large plan simulated serially took most of the API's 29 seconds; the result is unchanged."""
    import threading
    import time as _time

    from davdeploy import nova_apply_role_profile as profile

    policy = build_nova_apply_access_policy({"resource_changes": [
        {"mode": "managed", "type": "aws_dynamodb_table", "address": f"aws_dynamodb_table.t{index}",
         "change": {"actions": ["create"], "before": None, "after": {"name": f"pilot-table-{index}"}}}
        for index in range(4)]}, account_id=ACCOUNT, region="us-east-1").document
    active, peak, lock = [0], [0], threading.Lock()

    def simulate(**request):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        # Some resources answer later than others, so completion order differs from resource order.
        _time.sleep(0.01 + 0.02 * (int(request["ResourceArns"][0][-1]) % 3))
        with lock:
            active[0] -= 1
        return {"IsTruncated": False, "EvaluationResults": [
            {"EvalActionName": action, "EvalResourceName": request["ResourceArns"][0], "EvalDecision": "allowed"}
            for action in request["ActionNames"]]}

    class Iam:
        simulate_principal_policy = staticmethod(simulate)

    verified = profile._simulate_plan_permissions(Iam(), role_arn=ROLE_ARN, account_id=ACCOUNT,
                                                  session_policy=policy)
    resources = [resource for resource, _action in verified]
    assert resources == sorted(resources) and len(set(resources)) == 4
    assert 1 < peak[0] <= profile._SIMULATION_WORKERS
