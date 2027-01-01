from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime, timedelta

import pytest
from davdeploy import nova_apply_codebuild as worker
from davdeploy.nova_apply_clients import NovaApplyRoleCredentials
from davdeploy.nova_apply_contract import validate_nova_apply_request
from davdeploy.nova_apply_workspace import PreparedNovaApplyWorkspace
from davdeploy.nova_terraform_state_client import TerraformHTTPBackend
from test_nova_apply_contract import _request_document


class FrozenCredentials:
    access_key = "ASIA" + "A" * 16
    secret_key = "s" * 40
    token = "codebuild-session-token"


class Credentials:
    def get_frozen_credentials(self):
        return FrozenCredentials()


class FakeS3:
    def __init__(self):
        self.puts = []

    def put_object(self, **kwargs):
        self.puts.append(kwargs)
        return {
            "VersionId": "result-version-1",
            "ChecksumSHA256": kwargs["ChecksumSHA256"],
        }


def _request():
    document = _request_document()
    prefix = (
        "plans/nova-generated/apply-builds/"
        f"{document['codebuild_build_arn']}/artifacts/{document['run_id']}/"
    )
    document["staged_saved_plan"] = {
        **document["saved_plan"],
        "key": prefix + "saved.tfplan",
        "version_id": "staged-plan-version",
    }
    document["staged_execution_workspace"] = {
        **document["execution_workspace"],
        "key": prefix + "execution-workspace.tar.gz",
        "version_id": "staged-workspace-version",
    }
    return validate_nova_apply_request(
        document,
        expected_run_id=document["run_id"],
        expected_codebuild_project=document["codebuild_project"],
        expected_codebuild_build_arn=document["codebuild_build_arn"],
        expected_artifact_bucket=document["saved_plan"]["bucket"],
        require_staged_artifacts=True,
    )


def _environment(request):
    build_arn = request.codebuild_build_arn
    build_id = f"{request.codebuild_project}:build-abc123"
    return {
        worker.RUN_ID_ENV: request.run_id,
        "CODEBUILD_BUILD_ID": build_id,
        "CODEBUILD_BUILD_ARN": build_arn,
        "DAVDEPLOY_NOVA_APPLY_PROJECT_NAME": request.codebuild_project,
        "DAVDEPLOY_NOVA_APPLY_ARTIFACT_BUCKET": request.saved_plan.bucket,
        "DAVDEPLOY_NOVA_APPLY_BUCKET_OWNER": request.target_account_id,
        "DAVDEPLOY_NOVA_APPLY_KMS_KEY_ARN": (
            f"arn:aws:kms:{request.region}:{request.target_account_id}:key/"
            "11111111-2222-3333-4444-555555555555"
        ),
        "DAVDEPLOY_NOVA_APPLY_INPUT_URL": (
            "https://abc123.execute-api.us-east-1.amazonaws.com/api/v1/nova-apply/input"
        ),
        "DAVDEPLOY_NOVA_APPLY_CREDENTIAL_BROKER_URL": (
            "https://abc123.execute-api.us-east-1.amazonaws.com/api/v1/nova-apply/credentials"
        ),
        "DAVDEPLOY_TERRAFORM_STATE_ENABLED": "true",
        "DAVDEPLOY_TERRAFORM_STATE_BOOTSTRAP_URL": (
            "https://abc123.execute-api.us-east-1.amazonaws.com/api/v1/terraform-state/credentials"
        ),
        "DAVDEPLOY_TERRAFORM_STATE_API_URL": "https://api.davdeploy.tech",
        "AWS_DEFAULT_REGION": "us-east-1",
        "AWS_REGION": "us-east-1",
    }


def test_fixed_runner_initializes_tenant_state_and_applies_only_saved_plan(monkeypatch, tmp_path):
    request = _request()
    environment = _environment(request)
    environment["TF_CLI_ARGS_apply"] = "-destroy"
    environment["TF_WORKSPACE"] = "caller-selected"
    s3 = FakeS3()
    applied_credentials = NovaApplyRoleCredentials(
        role_arn=f"arn:aws:iam::{request.target_account_id}:role/davdeployNovaApply-connection-1",
        account_id=request.target_account_id,
        region=request.region,
        policy_version=request.manifest["customer_apply_access"]["version"],
        policy_sha256=request.manifest["customer_apply_access"]["session_policy_sha256"],
        access_key_id="ASIA" + "B" * 16,
        secret_access_key="S" * 40,
        session_token="temporary-session-token-long-enough",
        expires_at=datetime.now(UTC) + timedelta(minutes=50),
    )
    state = request.manifest["remote_state"]
    backend = TerraformHTTPBackend(
        state_id=state["state_id"],
        scope_sha256=state["scope_sha256"],
        address="https://api.davdeploy.tech/api/v1/terraform-state/" + state["state_id"],
        lock_address="https://api.davdeploy.tech/api/v1/terraform-state/" + state["state_id"] + "/lock",
        unlock_address="https://api.davdeploy.tech/api/v1/terraform-state/" + state["state_id"] + "/unlock",
        username="state-username-1234567890",
        password="state-password-1234567890-abcdefghijklmnopqrstuv",
        expires_at=datetime.now(UTC) + timedelta(minutes=55),
    )
    monkeypatch.setattr(worker.boto3, "Session", lambda **_kwargs: type("Session", (), {"get_credentials": lambda self: Credentials()})())
    monkeypatch.setattr(worker, "_trusted_terraform_binary", lambda: "/tmp/terraform")
    monkeypatch.setattr(
        worker,
        "prepare_nova_apply_workspace",
        lambda *_args, **_kwargs: PreparedNovaApplyWorkspace(
            root=tmp_path,
            saved_plan_path=tmp_path / "saved.tfplan",
            terraform_version="1.14.7",
            aws_provider_version="6.0.0",
            provider_lockfile_sha256="c" * 64,
        ),
    )
    monkeypatch.setattr(worker, "_verify_customer_identity", lambda *_args: None)

    calls = []

    def terraform_runner(_binary, arguments, **kwargs):
        calls.append((arguments, kwargs))
        stdout = json.dumps({"terraform_version": "1.14.7"}) if arguments == ["version", "-json"] else ""
        return subprocess.CompletedProcess(arguments, 0, stdout=stdout, stderr="")

    result = worker.run_nova_apply_build(
        request.run_id,
        environment=environment,
        s3_client=s3,
        input_requester=lambda **_kwargs: request,
        state_bootstrapper=lambda **_kwargs: backend,
        credential_requester=lambda **_kwargs: applied_credentials,
        terraform_runner=terraform_runner,
        workspace_root=tmp_path,
    )

    assert [call[0][0] for call in calls] == ["version", "init", "apply"]
    assert calls[1][0][1] == "-reconfigure"
    assert calls[2][0][-1] == str(tmp_path / "saved.tfplan")
    assert all("plan" not in call[0] for call in calls[2:])
    assert calls[1][1]["env"]["TF_HTTP_PASSWORD"] == backend.password
    assert "TF_CLI_ARGS_apply" not in calls[1][1]["env"]
    assert "TF_WORKSPACE" not in calls[1][1]["env"]
    assert calls[2][1]["env"]["AWS_ACCESS_KEY_ID"] == applied_credentials.access_key_id
    # The fixture declares no health assertions, so gate 5 cannot pass.
    assert result["execution_status"] == "APPLIED_UNHEALTHY"
    assert result["health"]["probes"][0]["code"] == "NO_HEALTH_ASSERTIONS"
    assert s3.puts[0]["Key"].endswith("/result.json")
    assert s3.puts[0]["ServerSideEncryption"] == "aws:kms"
    assert s3.puts[0]["IfNoneMatch"] == "*"
    assert s3.puts[0]["Metadata"]["davdeploy-build-id"] == request.codebuild_build_arn.rsplit("/", 1)[-1]


def test_runner_stops_before_any_credentials_when_remote_state_is_disabled(monkeypatch):
    request = _request()
    environment = _environment(request)
    environment["DAVDEPLOY_TERRAFORM_STATE_ENABLED"] = "false"
    calls = []
    monkeypatch.setattr(worker.boto3, "Session", lambda **_kwargs: type("Session", (), {"get_credentials": lambda self: Credentials()})())

    with pytest.raises(worker.NovaApplyBuildError, match="state is not enabled"):
        worker.run_nova_apply_build(
            request.run_id,
            environment=environment,
            input_requester=lambda **_kwargs: calls.append("input"),
            credential_requester=lambda **_kwargs: calls.append("customer-credentials"),
        )
    assert calls == []


def _failed_apply(monkeypatch, tmp_path, *, stderr="", **build_kwargs):
    """Run the build with a Terraform apply that exits 1; returns the error, the calls and the bucket."""
    request = _request()
    environment = _environment(request)
    s3 = FakeS3()
    state = request.manifest["remote_state"]
    backend = TerraformHTTPBackend(
        state_id=state["state_id"],
        scope_sha256=state["scope_sha256"],
        address="https://api.davdeploy.tech/api/v1/terraform-state/" + state["state_id"],
        lock_address="https://api.davdeploy.tech/api/v1/terraform-state/" + state["state_id"] + "/lock",
        unlock_address="https://api.davdeploy.tech/api/v1/terraform-state/" + state["state_id"] + "/unlock",
        username="state-username-1234567890",
        password="state-password-1234567890-abcdefghijklmnopqrstuv",
        expires_at=datetime.now(UTC) + timedelta(minutes=55),
    )
    applied_credentials = NovaApplyRoleCredentials(
        role_arn=f"arn:aws:iam::{request.target_account_id}:role/davdeployNovaApply-connection-1",
        account_id=request.target_account_id,
        region=request.region,
        policy_version=request.manifest["customer_apply_access"]["version"],
        policy_sha256=request.manifest["customer_apply_access"]["session_policy_sha256"],
        access_key_id="ASIA" + "B" * 16,
        secret_access_key="S" * 40,
        session_token="temporary-session-token-long-enough",
        expires_at=datetime.now(UTC) + timedelta(minutes=50),
    )
    monkeypatch.setattr(worker.boto3, "Session", lambda **_kwargs: type("Session", (), {"get_credentials": lambda self: Credentials()})())
    monkeypatch.setattr(worker, "_trusted_terraform_binary", lambda: "/tmp/terraform")
    monkeypatch.setattr(
        worker,
        "prepare_nova_apply_workspace",
        lambda *_args, **_kwargs: PreparedNovaApplyWorkspace(
            root=tmp_path,
            saved_plan_path=tmp_path / "saved.tfplan",
            terraform_version="1.14.7",
            aws_provider_version="6.0.0",
            provider_lockfile_sha256="c" * 64,
        ),
    )
    monkeypatch.setattr(worker, "_verify_customer_identity", lambda *_args: None)
    calls = []

    def terraform_runner(_binary, arguments, **kwargs):
        calls.append(arguments)
        stdout = json.dumps({"terraform_version": "1.14.7"}) if arguments == ["version", "-json"] else ""
        status = 1 if arguments[0] == "apply" else 0
        return subprocess.CompletedProcess(arguments, status, stdout=stdout,
                                           stderr=stderr if arguments[0] == "apply" else "")

    with pytest.raises(worker.NovaApplyBuildError, match="requires reconciliation") as error:
        worker.run_nova_apply_build(
            request.run_id,
            environment=environment,
            s3_client=s3,
            input_requester=lambda **_kwargs: request,
            state_bootstrapper=lambda **_kwargs: backend,
            credential_requester=lambda **_kwargs: applied_credentials,
            terraform_runner=terraform_runner,
            workspace_root=tmp_path,
            **build_kwargs,
        )
    return error.value, calls, s3


def test_nonzero_saved_plan_apply_requires_reconciliation(monkeypatch, tmp_path):
    error, calls, s3 = _failed_apply(monkeypatch, tmp_path)
    assert error.outcome_uncertain
    assert calls[-1][0] == "apply"
    assert s3.puts == []


def test_a_failed_container_service_create_records_why_from_its_events(monkeypatch, tmp_path):
    asked = []

    def service_events(request, credentials):
        asked.append(credentials.role_arn)
        return ("ECS service tasks failed health checks path=/healthz port=8080 codes=404",)

    stderr = ("Error: creating ECS Express Gateway Service\n\n  with aws_ecs_express_gateway_service.service,\n"
              "  on main.tf line 9\n")
    error, _calls, _s3 = _failed_apply(monkeypatch, tmp_path, stderr=stderr, service_events=service_events)
    assert error.diagnostics[0] == "ECS service tasks failed health checks path=/healthz port=8080 codes=404"
    assert error.diagnostics[1].startswith("Terraform aws_ecs_express_gateway_service.service creating ECS")
    assert asked and asked[0].endswith(":role/davdeployNovaApply-connection-1")
    # Any other failure never asks ECS.
    asked.clear()
    _failed_apply(monkeypatch, tmp_path, stderr="Error: creating ALB\n\n  with aws_lb.edge,\n",
                  service_events=service_events)
    assert asked == []


def test_service_events_become_fixed_vocabulary_facts():
    unhealthy = ("(service davdeploy-0123) (port 8080) is unhealthy in (target-group arn:aws:elasticloadbalancing:"
                 "us-east-1:111111111111:targetgroup/secret/abc) due to (reason Health checks failed with these "
                 "codes: [404, 500]).")
    assert worker.service_event_diagnostics([{"message": "(service x) has started 1 tasks: (task 1)."},
                                             {"message": unhealthy}], "/healthz") == (
        "ECS service tasks failed health checks path=/healthz port=8080 codes=404,500",)
    timed_out = "(service x) (port 80) is unhealthy in (target-group t) due to (reason Request timed out)."
    assert worker.service_event_diagnostics([{"message": timed_out}], None) == (
        "ECS service tasks failed health checks path=unknown port=80 timeout",)
    assert worker.service_event_diagnostics(
        [{"message": "(service x) is unable to consistently start tasks successfully."}], "/") == (
        "ECS service tasks failed to start",)
    assert worker.service_event_diagnostics([{"message": "(service x) has reached a steady state."}], "/") == ()


def test_runner_refuses_to_apply_when_credentials_cannot_cover_full_timeout(monkeypatch, tmp_path):
    request = _request()
    environment = _environment(request)
    state = request.manifest["remote_state"]
    backend = TerraformHTTPBackend(
        state_id=state["state_id"],
        scope_sha256=state["scope_sha256"],
        address="https://api.davdeploy.tech/api/v1/terraform-state/" + state["state_id"],
        lock_address="https://api.davdeploy.tech/api/v1/terraform-state/" + state["state_id"] + "/lock",
        unlock_address="https://api.davdeploy.tech/api/v1/terraform-state/" + state["state_id"] + "/unlock",
        username="state-username-1234567890",
        password="state-password-1234567890-abcdefghijklmnopqrstuv",
        expires_at=datetime.now(UTC) + timedelta(minutes=55),
    )
    short_lived_credentials = NovaApplyRoleCredentials(
        role_arn=f"arn:aws:iam::{request.target_account_id}:role/davdeployNovaApply-connection-1",
        account_id=request.target_account_id,
        region=request.region,
        policy_version=request.manifest["customer_apply_access"]["version"],
        policy_sha256=request.manifest["customer_apply_access"]["session_policy_sha256"],
        access_key_id="ASIA" + "B" * 16,
        secret_access_key="S" * 40,
        session_token="temporary-session-token-long-enough",
        expires_at=datetime.now(UTC) + timedelta(minutes=11),
    )
    monkeypatch.setattr(worker.boto3, "Session", lambda **_kwargs: type("Session", (), {"get_credentials": lambda self: Credentials()})())
    monkeypatch.setattr(worker, "_trusted_terraform_binary", lambda: "/tmp/terraform")
    monkeypatch.setattr(
        worker,
        "prepare_nova_apply_workspace",
        lambda *_args, **_kwargs: PreparedNovaApplyWorkspace(
            root=tmp_path,
            saved_plan_path=tmp_path / "saved.tfplan",
            terraform_version="1.14.7",
            aws_provider_version="6.0.0",
            provider_lockfile_sha256="c" * 64,
        ),
    )
    monkeypatch.setattr(worker, "_verify_customer_identity", lambda *_args: None)
    commands = []

    def terraform_runner(_binary, arguments, **kwargs):
        commands.append(arguments[0])
        stdout = json.dumps({"terraform_version": "1.14.7"}) if arguments == ["version", "-json"] else ""
        return subprocess.CompletedProcess(arguments, 0, stdout=stdout, stderr="")

    with pytest.raises(worker.NovaApplyBuildError, match="bounded execution window"):
        worker.run_nova_apply_build(
            request.run_id,
            environment=environment,
            s3_client=FakeS3(),
            input_requester=lambda **_kwargs: request,
            state_bootstrapper=lambda **_kwargs: backend,
            credential_requester=lambda **_kwargs: short_lived_credentials,
            terraform_runner=terraform_runner,
            workspace_root=tmp_path,
        )
    assert commands == ["version", "init"]


def test_terraform_failure_diagnostics_keep_only_fixed_vocabulary_facts():
    from davdeploy.nova_apply_codebuild import terraform_failure_diagnostics

    output = (
        "Error: creating API Gateway v2 Stage ($default): operation error ApiGatewayV2: CreateStage, "
        "https response error StatusCode: 403, RequestID: 1f0e, api error AccessDeniedException: "
        "User: arn:aws:sts::654654474502:assumed-role/x/y is not authorized to perform: apigateway:TagResource\n"
        "Error: creating DynamoDB Table (davdeploy-abc-table): operation error DynamoDB: CreateTable, "
        "https response error StatusCode: 400, RequestID: 2a, api error AccessDeniedException: secret-ish\n"
        "Error: Failed to save state\n"
    )
    diagnostics = terraform_failure_diagnostics(output)
    assert diagnostics == (
        "ApiGatewayV2 CreateStage 403 AccessDeniedException",
        "DynamoDB CreateTable 400 AccessDeniedException",
        "Failed to save state",
    )
    joined = " ".join(diagnostics)
    assert "arn:" not in joined and "654654474502" not in joined and "davdeploy-abc" not in joined
    assert terraform_failure_diagnostics("") == ()


def test_health_outcome_must_agree_with_status_and_shape():
    from davdeploy.nova_apply_dispatch import _valid_health_outcome

    healthy = {"contract": "davdeploy.nova-blueprint-health.v1", "status": "HEALTHY",
               "probes": [{"kind": "http_response", "target_resource_id": "stage", "passed": True, "code": "PASSED"}]}
    assert _valid_health_outcome("APPLIED_HEALTHY", healthy)
    assert not _valid_health_outcome("APPLIED_UNHEALTHY", healthy)
    assert not _valid_health_outcome("APPLIED_UNVERIFIED", healthy)
    lying = {**healthy, "probes": [{**healthy["probes"][0], "passed": False}]}
    assert not _valid_health_outcome("APPLIED_HEALTHY", lying)
    leaky = {**healthy, "probes": [{**healthy["probes"][0], "code": "body: secret text"}]}
    assert not _valid_health_outcome("APPLIED_HEALTHY", leaky)
    assert not _valid_health_outcome("APPLIED_HEALTHY", {**healthy, "extra": 1})



def test_health_gate_reads_applied_state_with_the_apply_session(tmp_path):
    request = _request()
    request.manifest["proposal_requirements"] = {
        "health_assertions": [{"kind": "http_response", "target_resource_id": "stage", "path": "/health"}]
    }
    calls = []

    def runner(_binary, arguments, **kwargs):
        calls.append((arguments, kwargs["env"]))
        return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps({"values": {"root_module": {}}}), stderr="")

    credentials = NovaApplyRoleCredentials(
        role_arn=f"arn:aws:iam::{request.target_account_id}:role/davdeployNovaApply-connection-1",
        account_id=request.target_account_id, region=request.region, policy_version="v", policy_sha256="0" * 64,
        access_key_id="ASIA" + "C" * 16, secret_access_key="S" * 40, session_token="t" * 40,
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
    )
    health = worker._blueprint_health_gate(
        request, root=tmp_path, runner=runner, terraform_binary="/tmp/terraform",
        env={"AWS_ACCESS_KEY_ID": credentials.access_key_id}, credentials=credentials, timeout=60,
        health_credentials=lambda _api: pytest.fail("no probe credentials without an endpoint"),
    )
    assert calls[0][0] == ["show", "-json", "-no-color"]
    assert health["status"] == "UNHEALTHY"
    assert health["probes"][0]["code"] == "ENDPOINT_UNAVAILABLE"


def test_destroy_only_plan_prepares_teardown_before_apply_and_verifies_after():
    from davdeploy.nova_apply_codebuild import _destroy_only, _post_apply_outcome, _teardown_suffix

    request = _request()
    assert not _destroy_only({"summary": {"create_count": 1, "delete_count": 1}})
    assert _destroy_only({"summary": {"create_count": 0, "update_count": 0, "replacement_count": 0, "delete_count": 20}})

    from davdeploy.nova_apply_access import BlueprintApplyScope, blueprint_apply_access_policy

    approved = blueprint_apply_access_policy(
        account_id=request.target_account_id, region=request.region,
        scope=BlueprintApplyScope(name_suffix="b" * 20, project_tag="sha256:" + "c" * 64),
    ).document
    request.manifest["customer_apply_access"] = {"session_policy": approved}
    assert _teardown_suffix(request) == "b" * 20
    request.manifest["customer_apply_access"] = {"session_policy": {"Statement": []}}
    with pytest.raises(worker.NovaApplyBuildError):
        _teardown_suffix(request)

    verified = {"status": "DESTROYED_VERIFIED", "checked": 5, "survivors": []}
    name, outcome, status = _post_apply_outcome(
        request, object(), lambda *_a, **_k: verified, lambda *_a, **_k: pytest.fail("no health on destroy"),
        {"credentials": None}, lambda _api: pytest.fail("no health credentials on destroy"),
    )
    assert (name, outcome, status) == ("teardown", verified, "DESTROYED_VERIFIED")


def test_teardown_outcome_must_agree_with_status_and_shape():
    from davdeploy.nova_apply_dispatch import _valid_teardown_outcome, customer_teardown_outcome

    done = {"status": "DESTROYED_VERIFIED", "checked": 5, "survivors": []}
    assert _valid_teardown_outcome("DESTROYED_VERIFIED", done)
    assert not _valid_teardown_outcome("TEARDOWN_INCOMPLETE", done)
    partial = {"status": "TEARDOWN_INCOMPLETE", "checked": 5,
               "survivors": [{"kind": "table", "name": "davdeploy-" + "a" * 20 + "-records", "code": "STILL_PRESENT"}]}
    assert _valid_teardown_outcome("TEARDOWN_INCOMPLETE", partial)
    assert not _valid_teardown_outcome("DESTROYED_VERIFIED", partial)
    assert not _valid_teardown_outcome("TEARDOWN_INCOMPLETE", {**partial, "survivors": [{**partial["survivors"][0], "name": "x"}]})
    assert not _valid_teardown_outcome("DESTROYED_VERIFIED", {**done, "checked": 0})
    assert customer_teardown_outcome("TEARDOWN_INCOMPLETE", partial) == {
        "status": "TEARDOWN_INCOMPLETE",
        "checked": 5,
        "survivors": partial["survivors"],
        "retained": [],
        "discarded": [],
        "removed": [],
    }
    assert customer_teardown_outcome("TEARDOWN_INCOMPLETE", {**partial, "debug": "secret"}) is None


def test_teardown_outcome_accepts_the_relational_record_the_runner_writes():
    from davdeploy.nova_apply_dispatch import _valid_teardown_outcome

    snapshot = {"kind": "final_snapshot", "name": "davdeploy-c17534630b5dfcafebe9-final", "code": "RETAINED"}
    # The exact shape of the hosted PostgreSQL teardown record.
    done = {"status": "DESTROYED_VERIFIED", "checked": 10, "survivors": [], "retained": [snapshot]}
    assert _valid_teardown_outcome("DESTROYED_VERIFIED", done)
    assert not _valid_teardown_outcome("DESTROYED_VERIFIED", {**done, "retained": []})
    assert not _valid_teardown_outcome("DESTROYED_VERIFIED", {**done, "retained": [{**snapshot, "kind": "table"}]})
    assert not _valid_teardown_outcome("DESTROYED_VERIFIED", {**done, "extra": 1})
    lost = {"kind": "final_snapshot", "name": snapshot["name"], "code": "NOT_RETAINED"}
    assert _valid_teardown_outcome(
        "TEARDOWN_INCOMPLETE", {"status": "TEARDOWN_INCOMPLETE", "checked": 10, "survivors": [lost]})
    assert not _valid_teardown_outcome("DESTROYED_VERIFIED", {**done, "survivors": [lost]})
    for kind, name in (("security_group", "sg-0123456789abcdef0"), ("subnet", "subnet-0123abcd"),
                       ("vpc", "vpc-0123456789abcdef0"), ("database_cluster", "davdeploy-c1-database")):
        partial = {"status": "TEARDOWN_INCOMPLETE", "checked": 10,
                   "survivors": [{"kind": kind, "name": name, "code": "STILL_PRESENT"}]}
        assert _valid_teardown_outcome("TEARDOWN_INCOMPLETE", partial)
    assert not _valid_teardown_outcome("TEARDOWN_INCOMPLETE", {"status": "TEARDOWN_INCOMPLETE", "checked": 10,
        "survivors": [{"kind": "vpc", "name": "davdeploy-not-an-id", "code": "STILL_PRESENT"}]})
    assert not _valid_teardown_outcome("TEARDOWN_INCOMPLETE", {"status": "TEARDOWN_INCOMPLETE", "checked": 10,
        "survivors": [{"kind": "table", "name": "davdeploy-a-records", "code": "NOT_RETAINED"}]})


def test_apply_window_bounds_agree_from_broker_to_runner():
    """An Aurora apply runs most of an hour: every credential must outlast the bound."""
    from datetime import timedelta as _td

    from davdeploy import nova_apply_clients, nova_terraform_state_client, runner_credentials
    from davdeploy.nova_apply_codebuild import APPLY_TIMEOUT_SECONDS

    # Long enough for an Aurora writer and cluster to delete (over 12 minutes on AWS).
    assert APPLY_TIMEOUT_SECONDS >= 30 * 60
    # The runner refuses to start unless both credentials cover the bound plus 30 s.
    window = _td(seconds=APPLY_TIMEOUT_SECONDS + 30)
    assert _td(seconds=runner_credentials.NOVA_APPLY_SESSION_SECONDS) > window
    assert _td(seconds=runner_credentials.TERRAFORM_STATE_CREDENTIAL_SECONDS) > window
    # Each client accepts what its broker issues, and the role's MaxSessionDuration caps it.
    assert runner_credentials.NOVA_APPLY_SESSION_SECONDS <= 3600
    assert _td(seconds=runner_credentials.NOVA_APPLY_SESSION_SECONDS) <= nova_apply_clients.MAX_APPLY_CREDENTIAL_TTL
    assert (_td(seconds=runner_credentials.TERRAFORM_STATE_CREDENTIAL_SECONDS)
            <= nova_terraform_state_client.MAX_CREDENTIAL_TTL)


def test_container_teardown_reads_its_tenant_suffix_from_the_service_scope():
    """Teardown run 991ea9ec stopped here: the container scope has no tenant bucket."""
    from davdeploy.nova_apply_access import BlueprintApplyScope, blueprint_apply_access_policy
    from davdeploy.nova_apply_codebuild import _teardown_suffix

    request = _request()
    approved = blueprint_apply_access_policy(
        account_id=request.target_account_id, region=request.region,
        scope=BlueprintApplyScope(name_suffix="d" * 20, project_tag="sha256:" + "c" * 64, container=True),
    ).document
    request.manifest["customer_apply_access"] = {"session_policy": approved}
    assert _teardown_suffix(request) == "d" * 20


@pytest.mark.parametrize("flags", [{"vm": True}, {"static_site": True}, {}])
def test_every_blueprints_destroy_session_names_its_tenant(flags):
    """A hosted VM teardown refused to start: its session names only the image repository."""
    from davdeploy.nova_apply_access import BlueprintApplyScope, blueprint_apply_access_policy
    from davdeploy.nova_apply_codebuild import _teardown_suffix

    request = _request()
    approved = blueprint_apply_access_policy(
        account_id=request.target_account_id, region=request.region,
        scope=BlueprintApplyScope(name_suffix="d" * 20, project_tag="sha256:" + "c" * 64, **flags),
    ).document
    request.manifest["customer_apply_access"] = {"session_policy": approved}
    assert _teardown_suffix(request) == "d" * 20


@pytest.mark.parametrize("runner_type", ["aws_instance", "aws_eks_cluster"])
def test_container_health_reaches_vm_and_kubernetes_through_cloudfront(tmp_path, runner_type):
    request = _request()
    state = {"values": {"root_module": {"resources": [
        {"mode": "managed", "type": runner_type, "values": {}},
        {"mode": "managed", "type": "aws_cloudfront_distribution", "address": "aws_cloudfront_distribution.edge",
         "values": {"domain_name": "d8b0bms5ya1f4.cloudfront.net"}},
    ]}}}
    sent = []

    def runner(_binary, arguments, **_kwargs):
        return subprocess.CompletedProcess(arguments, 0, stdout=json.dumps(state), stderr="")

    def send(method, url, headers, body):
        sent.append(url)
        return 200, b"ok"

    health = worker._container_health_gate(
        request, [{"kind": "http_response", "target_resource_id": "service", "path": "/healthz"}],
        root=tmp_path, runner=runner, terraform_binary="/tmp/terraform", env={}, timeout=60, send=send,
    )
    assert sent == ["https://d8b0bms5ya1f4.cloudfront.net/healthz"]
    assert health["status"] == "HEALTHY"


def test_terraform_errors_without_an_aws_operation_name_their_block_and_heading():
    from davdeploy.nova_apply_codebuild import terraform_failure_diagnostics

    output = (
        "Error: local-exec provisioner error\n\n  with terraform_data.container_image_push,\n"
        "  on main.tf.json line 1, in resource \"terraform_data\" \"container_image_push\":\n"
        "Error running command 'python3.12 -m x': exit status 1. Output: secret repo davdeploy-abc-app\n"
        "Error: waiting for ECS Express Gateway Service (davdeploy-abc) create: timeout while waiting\n"
        "  with aws_ecs_express_gateway_service.web,\n"
        "Error: creating DynamoDB Table (davdeploy-abc-table): operation error DynamoDB: CreateTable, "
        "https response error StatusCode: 400, RequestID: 2a, api error AccessDeniedException: x\n"
    )
    diagnostics = terraform_failure_diagnostics(output)
    assert diagnostics == (
        "DynamoDB CreateTable 400 AccessDeniedException",
        "Terraform terraform_data.container_image_push local-exec provisioner error",
        "Terraform aws_ecs_express_gateway_service.web waiting for ECS Express Gateway Service",
    )
    assert "davdeploy-abc" not in " ".join(diagnostics) and "secret" not in " ".join(diagnostics)


def _validated(document):
    return validate_nova_apply_request(
        document,
        expected_run_id=document["run_id"],
        expected_codebuild_project=document["codebuild_project"],
        expected_codebuild_build_arn=document["codebuild_build_arn"],
        expected_artifact_bucket=document["saved_plan"]["bucket"],
    )


def test_only_a_teardown_may_discard_the_database_final_snapshot():
    from davdeploy.generated_plan_artifacts import canonical_json_digest
    from davdeploy.nova_apply_contract import NovaApplyContractError

    def with_summary(**counts):
        document = _request_document()
        manifest = {**document["manifest"], "summary": {
            "create_count": 0, "update_count": 0, "replacement_count": 0, "delete_count": 0, **counts}}
        digest = canonical_json_digest(manifest)
        return {**document, "manifest": manifest, "manifest_sha256": digest,
                "approval": {**document["approval"], "approved_manifest_sha256": digest}}

    deploy, teardown = with_summary(create_count=9), with_summary(delete_count=9)
    assert _validated(deploy).database_final_snapshot == "RETAIN"
    with pytest.raises(NovaApplyContractError, match="only a teardown"):
        _validated({**deploy, "database_final_snapshot": "DISCARD"})
    assert _validated({**teardown, "database_final_snapshot": "DISCARD"}).database_final_snapshot == "DISCARD"
    with pytest.raises(NovaApplyContractError):
        _validated({**teardown, "database_final_snapshot": "DROP"})


def test_after_a_discard_the_apply_runs_on_what_the_session_has_left():
    now = datetime(2026, 12, 27, 12, tzinfo=UTC)
    # Twenty minutes into an hour-long session: 40 minutes are left, less 30 s.
    left = worker._remaining_apply_seconds(now + timedelta(minutes=40), now + timedelta(minutes=45), now=now,
                                           bound=worker.APPLY_TIMEOUT_SECONDS)
    assert left == 40 * 60 - 30
    assert worker._remaining_apply_seconds(now + timedelta(hours=2), now + timedelta(hours=2), now=now,
                                           bound=worker.APPLY_TIMEOUT_SECONDS) == worker.APPLY_TIMEOUT_SECONDS
    with pytest.raises(worker.NovaApplyBuildError, match="plan it again"):
        worker._remaining_apply_seconds(now + timedelta(minutes=10), now + timedelta(hours=1), now=now,
                                        bound=worker.APPLY_TIMEOUT_SECONDS)
    # The delete is bounded so that, from a fresh session, the rest always fits.
    from davdeploy import runner_credentials
    from davdeploy.nova_teardown import DATABASE_DISCARD_TIMEOUT_SECONDS
    assert (runner_credentials.NOVA_APPLY_SESSION_SECONDS - DATABASE_DISCARD_TIMEOUT_SECONDS - 120
            >= worker.MIN_APPLY_AFTER_DISCARD_SECONDS)


def test_teardown_outcome_accepts_a_discarded_snapshot_only_as_a_snapshot():
    from davdeploy.nova_apply_dispatch import _valid_teardown_outcome

    gone = {"kind": "final_snapshot", "name": "davdeploy-c17534630b5dfcafebe9-final-75990aa8869f", "code": "DISCARDED"}
    done = {"status": "DESTROYED_VERIFIED", "checked": 10, "survivors": [], "discarded": [gone]}
    assert _valid_teardown_outcome("DESTROYED_VERIFIED", done)
    assert not _valid_teardown_outcome("DESTROYED_VERIFIED", {**done, "discarded": []})
    assert not _valid_teardown_outcome("DESTROYED_VERIFIED", {**done, "discarded": [{**gone, "kind": "table"}]})
    assert not _valid_teardown_outcome("DESTROYED_VERIFIED", {**done, "discarded": [{**gone, "code": "RETAINED"}]})
