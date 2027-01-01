"""Customer builds run in the customer's own AWS account (customer_builds.py)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from davdeploy import customer_builds, lambda_worker
from davdeploy.customer_builds import (
    MAX_POLL_ATTEMPTS,
    POLL_SOURCE,
    assume_build_session,
    build_session_policy,
    is_customer_build,
)
from davdeploy.nova_apply_access import build_nova_apply_role_policy
from davdeploy.service import CloudExecutionRun
from test_cloud_execution import founder, make_service

ROOT = Path(__file__).resolve().parents[1]
ACCOUNT = "111122223333"
CONNECTION = "6b0f2c1e-1234-4abc-9def-0123456789ab"
BUILD = f"davdeploy-image-build-{CONNECTION}:11111111-2222-3333-4444-555555555555"
ARN = f"arn:aws:codebuild:eu-north-1:{ACCOUNT}:build/{BUILD}"


def test_the_build_session_reaches_only_this_connections_builders_and_their_logs():
    policy = build_session_policy(ACCOUNT, CONNECTION)
    assert len(json.dumps(policy, separators=(",", ":"))) < 2048  # STS's session-policy limit
    actions = {action for statement in policy["Statement"] for action in statement["Action"]}
    assert actions == {"codebuild:BatchGetBuilds", "codebuild:BatchGetProjects", "codebuild:StartBuild",
                       "codebuild:StopBuild", "logs:FilterLogEvents"}
    resources = [resource for statement in policy["Statement"] for resource in statement["Resource"]]
    assert all(ACCOUNT in resource and CONNECTION in resource for resource in resources)


def test_the_session_uses_the_deploy_role_its_external_id_and_the_build_session_name():
    calls = []

    class Sts:
        def assume_role(self, **request):
            calls.append(request)
            return {"Credentials": {"AccessKeyId": "a", "SecretAccessKey": "b", "SessionToken": "c"}}

    assume_build_session(account_id=ACCOUNT, connection_id=CONNECTION, external_id="ext", sts=Sts())
    assert calls[0]["RoleArn"] == f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-{CONNECTION}"
    assert calls[0]["RoleSessionName"].startswith("davdeploy-build-")
    assert calls[0]["ExternalId"] == "ext"
    assert json.loads(calls[0]["Policy"]) == build_session_policy(ACCOUNT, CONNECTION)
    with pytest.raises(customer_builds.CustomerBuildError):
        assume_build_session(account_id="bad", connection_id=CONNECTION, external_id="ext", sts=Sts())


def test_customer_builds_are_told_apart_from_davdeploys_own():
    assert is_customer_build(BUILD) and is_customer_build(ARN)
    assert not is_customer_build("davdeploy-customer-executor:1")
    assert not is_customer_build("davdeploy-nova-plan-only:1")


def test_the_deploy_role_still_fits_iams_inline_limit_with_the_builds_ceiling():
    policy = build_nova_apply_role_policy(f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-{CONNECTION}")
    ceiling = next(statement for statement in policy["Statement"] if "NotAction" in statement)
    assert "codebuild:*" in ceiling["NotAction"]
    assert len(json.dumps(policy, separators=(",", ":"))) <= 10_240 - 100


class _Loader(yaml.SafeLoader):
    pass


for _tag in ("!Sub", "!Ref", "!GetAtt"):
    _Loader.add_constructor(_tag, lambda loader, node: loader.construct_scalar(node))


def test_the_connection_stack_creates_locked_down_builders():
    template = yaml.load((ROOT / "infrastructure/cloudformation/customer-nova-apply-role.yaml").read_text(),
                         Loader=_Loader)
    resources = template["Resources"]
    role = resources["BuilderRole"]["Properties"]
    assert role["AssumeRolePolicyDocument"]["Statement"][0]["Principal"] == {"Service": "codebuild.amazonaws.com"}
    assert "ManagedPolicyArns" not in role
    [statement] = role["Policies"][0]["PolicyDocument"]["Statement"]
    assert statement["Action"] == ["logs:CreateLogStream", "logs:PutLogEvents"]
    for name, privileged in (("ImageBuildProject", True), ("SiteBuildProject", False)):
        project = resources[name]["Properties"]
        assert project["TimeoutInMinutes"] == 20 and project["QueuedTimeoutInMinutes"] == 15
        assert project["ConcurrentBuildLimit"] == 2
        assert project["Environment"]["PrivilegedMode"] is privileged
        assert project["Source"]["Type"] == "NO_SOURCE" and "DAVDEPLOY_STEP upload" in project["Source"]["BuildSpec"]
        assert project["ServiceRole"] == "BuilderRole.Arn"
    assert resources["NovaApplyBuildsPolicy"]["Properties"]["Roles"] == ["NovaApplyRole"]


class _Logs:
    def filter_log_events(self, **request):
        return {"events": [{"message": "DAVDEPLOY_STEP source\n"}, {"message": "DAVDEPLOY_STEP dockerfile\n"}]}


class _CodeBuild:
    def __init__(self, status):
        self.status = status

    def batch_get_builds(self, *, ids):
        assert ids == [BUILD]
        return {"builds": [{"buildStatus": self.status, "arn": ARN,
                            "logs": {"groupName": f"/aws/codebuild/davdeploy-image-build-{CONNECTION}",
                                     "streamName": "s1"}}]}


class _Session:
    def __init__(self, status):
        self.status, self.regions = status, []

    def client(self, service, region_name):
        self.regions.append(region_name)
        return _CodeBuild(self.status) if service == "codebuild" else _Logs()


def _submitted_run(service):
    run = CloudExecutionRun(
        organization_id=founder().organization_id, revision_id="revision-1", project_id="project-1",
        profile="aws-serverless-api", state="SUBMITTED", mode="AUTHENTICATED_SERVERLESS_CERTIFICATION",
        attempt=1, command={"operation": "build-artifact"},
        evidence={"result_s3_uri": "s3://results/run/result.json",
                  "execution_environment": {"DAVDEPLOY_ARTIFACT_KIND": "container-image",
                                            "EXPECTED_AWS_ACCOUNT_ID": ACCOUNT,
                                            "DAVDEPLOY_CUSTOMER_CONNECTION_ID": CONNECTION}},
        outputs={"codebuild_build_id": BUILD, "codebuild_build_arn": ARN},
        content_digest="a" * 64, requested_by_subject=founder().subject,
    )
    service.db.add(run)
    service.db.commit()
    return run


def _no_davdeploy_clients(monkeypatch):
    def refuse(name, *args, **kwargs):
        raise AssertionError(f"a customer build must not be read with DavDeploy's own {name} client")

    monkeypatch.setattr("davdeploy.service.boto3.client", refuse)


def test_a_running_customer_build_is_read_again_later(monkeypatch):
    service, _ = make_service()
    run = _submitted_run(service)
    session, polls = _Session("IN_PROGRESS"), []
    service.customer_build_session_factory = lambda environment: session
    monkeypatch.setattr("davdeploy.service.enqueue_poll", lambda build_id, region, attempt: polls.append(
        (build_id, region, attempt)))
    _no_davdeploy_clients(monkeypatch)

    assert service.poll_customer_build(BUILD, attempt=3) is False
    assert polls == [(BUILD, "eu-north-1", 4)]
    assert set(session.regions) == {"eu-north-1"}
    assert service.db.get(CloudExecutionRun, run.id).state == "SUBMITTED"


def test_a_failed_customer_build_is_explained_from_the_customers_own_logs(monkeypatch):
    service, _ = make_service()
    run = _submitted_run(service)
    service.customer_build_session_factory = lambda environment: _Session("FAILED")
    _no_davdeploy_clients(monkeypatch)

    assert service.poll_customer_build(BUILD) is True
    refreshed = service.db.get(CloudExecutionRun, run.id)
    assert refreshed.state == "FAILED"
    assert refreshed.outputs["failure_reason"].startswith("The repository has no Dockerfile at its root.")


def test_a_build_that_can_never_be_read_fails_after_the_last_poll(monkeypatch):
    service, _ = make_service()
    run = _submitted_run(service)

    def unreachable(environment):
        raise customer_builds.CustomerBuildError("no access")

    service.customer_build_session_factory = unreachable
    polls = []
    monkeypatch.setattr("davdeploy.service.enqueue_poll", lambda *args, **kwargs: polls.append(kwargs))
    assert service.poll_customer_build(BUILD, attempt=0) is False
    assert polls[0]["attempt"] == 1
    assert service.poll_customer_build(BUILD, attempt=MAX_POLL_ATTEMPTS - 1) is True
    refreshed = service.db.get(CloudExecutionRun, run.id)
    assert refreshed.state == "FAILED"
    assert "could not read the build's result from your AWS account" in refreshed.outputs["failure_reason"]


def test_the_worker_sends_poll_messages_to_the_customer_build_reader(monkeypatch):
    seen = []

    class Service:
        def __init__(self, db):
            pass

        def poll_customer_build(self, build_id, attempt):
            seen.append((build_id, attempt))
            return True

        def reconcile_cloud_execution_build(self, build_id):
            raise AssertionError("a poll is not an EventBridge completion")

        def next_worker_dispatch_queue_index(self, count):
            return 0

        def __getattr__(self, name):
            return lambda: False

    class Db:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(lambda_worker, "ProductService", Service)
    monkeypatch.setattr(lambda_worker, "SessionLocal", Db)
    body = json.dumps({"source": POLL_SOURCE, "detail": {"build-id": BUILD, "attempt": 2}})
    result = lambda_worker.handler({"Records": [{"body": body}]}, None)
    assert seen == [(BUILD, 2)] and result["processed"] == 1
