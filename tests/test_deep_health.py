"""/healthz/deep and the post-deploy gate that rolls back a deploy that fails it (#1015)."""

from __future__ import annotations

import importlib.util
import io
import json
import urllib.error
from pathlib import Path

from davdeploy import main
from davdeploy.deep_health import DeepHealth
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "post_deploy_gate", ROOT / "scripts/ops/post_deploy_gate.py"
)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


class Session:
    def __init__(self, fail=False):
        self.fail, self.closed = fail, False

    def execute(self, statement):
        if self.fail:
            raise RuntimeError("relation does not exist: arn:aws:secret")
        return self

    def scalar(self):
        return 0

    def close(self):
        self.closed = True


class Secrets:
    def __init__(self, denied=()):
        self.denied, self.calls = set(denied), []

    def get_secret_value(self, SecretId):
        self.calls.append(SecretId)
        if SecretId in self.denied:
            raise RuntimeError(f"AccessDenied on {SecretId}")
        return {"SecretString": "never-returned"}


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


def _health(monkeypatch, secrets, session=None, clock=None):
    monkeypatch.setenv("DAVDEPLOY_GITHUB_APP_CREDENTIAL_SECRET_ARN", "arn:credential")
    monkeypatch.setenv("DAVDEPLOY_GITHUB_APP_OAUTH_SECRET_ARN", "arn:oauth")
    for name in (
        "DAVDEPLOY_LOCAL_SIGNING_KEY_SECRET_ARN",
        "DAVDEPLOY_EDGE_ORIGIN_TOKEN_SSM_PARAMETER",
        "DAVDEPLOY_RESEND_API_KEY_SSM_PARAMETER",
    ):
        monkeypatch.delenv(name, raising=False)
    return DeepHealth(
        session_factory=lambda: session or Session(),
        secrets_client=lambda: secrets,
        clock=clock or Clock(),
    )


def test_a_secret_the_role_cannot_read_fails_the_check_without_leaking_its_name(monkeypatch):
    healthy, checks = _health(monkeypatch, Secrets(denied={"arn:oauth"})).run()
    assert not healthy
    assert checks == {"database": "ok", "github-app-credential": "ok", "github-app-oauth": "failed"}
    assert "arn" not in json.dumps(checks)


def test_a_database_failure_fails_the_check_and_the_session_is_closed(monkeypatch):
    session = Session(fail=True)
    healthy, checks = _health(monkeypatch, Secrets(), session=session).run()
    assert not healthy and checks["database"] == "failed" and session.closed


def test_a_pass_is_cached_briefly_and_a_failure_never(monkeypatch):
    clock, secrets = Clock(), Secrets()
    health = _health(monkeypatch, secrets, clock=clock)
    assert health.run()[0] and health.run()[0]
    assert len(secrets.calls) == 2  # the second run came from the cache
    clock.now = 61
    secrets.denied.add("arn:oauth")
    assert not health.run()[0] and not health.run()[0]
    assert len(secrets.calls) == 6  # failures re-check every time


def test_the_endpoint_returns_503_with_check_names_only(monkeypatch):
    class Failing:
        def run(self):
            return False, {"database": "ok", "github-app-oauth": "failed"}

    monkeypatch.setattr(main, "DEEP_HEALTH", Failing())
    monkeypatch.delenv("DAVDEPLOY_EDGE_ORIGIN_TOKEN_SSM_PARAMETER", raising=False)
    response = TestClient(main.app).get("/healthz/deep")
    assert response.status_code == 503
    assert response.json() == {
        "status": "failed",
        "product": "davdeploy",
        "checks": {"database": "ok", "github-app-oauth": "failed"},
    }
    assert response.headers["cache-control"] == "no-store"


class Response:
    def __init__(self, status, body):
        self.status, self._body = status, json.dumps(body).encode()

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_the_gate_retries_until_deep_health_passes(monkeypatch):
    monkeypatch.setattr(gate.time, "sleep", lambda seconds: None)
    answers = [
        urllib.error.HTTPError(
            "u", 503, "x", {}, io.BytesIO(b'{"status":"failed","checks":{"database":"failed"}}')
        ),
        Response(200, {"status": "ok", "checks": {"database": "ok"}}),
    ]

    def opener(request, timeout):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    assert gate.check("https://api.example.com/healthz/deep", 60, interval=0, opener=opener)


def test_the_gate_gives_up_at_the_deadline(monkeypatch):
    monkeypatch.setattr(gate.time, "sleep", lambda seconds: None)

    def opener(request, timeout):
        return Response(200, {"status": "failed"})

    assert not gate.check("https://api.example.com/healthz/deep", 0, interval=1, opener=opener)


class Lambda:
    def __init__(self):
        self.code = {"davdeploy-api": "new", "davdeploy-worker": "new"}
        self.calls = []

    def get_function_configuration(self, FunctionName):
        return {
            "CodeSha256": self.code[FunctionName],
            "Environment": {"Variables": {"K": FunctionName}},
        }

    def update_function_code(self, FunctionName, **code):
        self.calls.append(("code", FunctionName, code))
        self.code[FunctionName] = "old"

    def update_function_configuration(self, FunctionName, Environment):
        self.calls.append(("env", FunctionName, Environment))

    def get_waiter(self, name):
        assert name == "function_updated_v2"

        class Waiter:
            def wait(self, FunctionName):
                pass

        return Waiter()


class Ssm:
    def __init__(self):
        self.value, self.puts = "old-config", []

    def get_parameter(self, Name):
        return {"Parameter": {"Value": self.value}}

    def put_parameter(self, **arguments):
        self.puts.append(arguments)


def test_snapshot_then_rollback_restores_the_parameter_code_and_environment(tmp_path):
    state = {
        "values": {
            "root_module": {
                "resources": [
                    {
                        "address": "aws_lambda_function.api",
                        "values": {
                            "function_name": "davdeploy-api",
                            "s3_bucket": "b",
                            "s3_key": "k1",
                            "s3_object_version": "v1",
                        },
                    },
                    {
                        "address": "aws_lambda_function.worker",
                        "values": {
                            "function_name": "davdeploy-worker",
                            "s3_bucket": "b",
                            "s3_key": "k1",
                            "s3_object_version": "v1",
                        },
                    },
                    {
                        "address": "aws_ssm_parameter.runtime_config",
                        "values": {"name": "/davdeploy/runtime-config"},
                    },
                ]
            }
        }
    }
    (tmp_path / "state.json").write_text(json.dumps(state))
    functions, ssm = Lambda(), Ssm()
    functions.code = {"davdeploy-api": "old", "davdeploy-worker": "old"}
    gate.snapshot(tmp_path / "state.json", tmp_path / "rollback", functions, ssm)
    assert oct((tmp_path / "rollback/snapshot.json").stat().st_mode & 0o777) == "0o600"

    functions.code = {"davdeploy-api": "new", "davdeploy-worker": "new"}  # the deploy happened
    gate.rollback(tmp_path / "rollback", functions, ssm)
    assert ssm.puts == [
        {"Name": "/davdeploy/runtime-config", "Value": "old-config", "Overwrite": True}
    ]
    assert (
        "code",
        "davdeploy-api",
        {"S3Bucket": "b", "S3Key": "k1", "S3ObjectVersion": "v1"},
    ) in functions.calls
    assert ("env", "davdeploy-worker", {"Variables": {"K": "davdeploy-worker"}}) in functions.calls
    assert functions.code == {"davdeploy-api": "old", "davdeploy-worker": "old"}


def test_the_apply_workflow_gates_every_apply_even_a_half_finished_one():
    workflow = (ROOT / ".github/workflows/terraform-apply.yml").read_text()
    assert workflow.index("post_deploy_gate.py snapshot") < workflow.index(
        "terraform apply -input=false tfplan"
    )
    gate_step = workflow.split(
        "- name: Check deep health, and roll back the Lambdas if it fails", 1
    )[1]
    assert "if: always() && steps.apply.outputs.snapshot == 'ready'" in gate_step
    assert "/healthz/deep" in gate_step and "rollback --snapshot" in gate_step
    uptime = (ROOT / "scripts/ops/ensure_uptime_checks.py").read_text()
    assert '"ResourcePath": "/healthz/deep"' in uptime


def test_the_gate_names_itself_because_cloudflare_refuses_python_urllib():
    seen = []

    def opener(request, timeout):
        seen.append(request.get_header("User-agent"))
        return Response(200, {"status": "ok", "checks": {}})

    assert gate.check("https://api.example.com/healthz/deep", 60, interval=0, opener=opener)
    assert seen == ["davdeploy-post-deploy-gate"]


def test_the_deep_check_has_a_public_route_like_healthz():
    main = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    route = main.split('resource "aws_apigatewayv2_route" "deep_health"', 1)[1].split("\n}", 1)[0]
    assert 'route_key = "GET /healthz/deep"' in route
    assert "authoriz" not in route
