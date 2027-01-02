"""The CLI and the MCP server drive the customer lifecycle with the web app's own requests."""

from __future__ import annotations

import io
import json

import httpx
import pytest
from davdeploy import cli, mcp
from davdeploy.client import ProductApiClient

REVISION = {"id": "rev-1", "content_digest": "d" * 64,
            "content": {"target": {"account_id": "123456789012", "region": "us-east-1"}}}


class Recorder:
    def __init__(self):
        self.calls: list[tuple[str, str, dict | None, dict]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, request.url.raw_path.decode(), body, dict(request.headers)))
        path = request.url.path
        if path.endswith("/customer-plan-revisions/rev-1") and request.method == "GET":
            return httpx.Response(200, json=REVISION)
        if path == "/api/v1/intents":
            return httpx.Response(201, json={"id": "intent-1"})
        if path.endswith("/plans"):
            return httpx.Response(201, json={"id": "plan-1"})
        if path.endswith("/inventory-snapshots"):
            return httpx.Response(200, json=[{"id": "s-1", "region": "us-east-1"}])
        if path.endswith("/aws-verify"):
            return httpx.Response(202, json={"id": "job-1", "state": "QUEUED"})
        if "/aws-verification-jobs/" in path:
            return httpx.Response(200, json={"id": "job-1", "state": "SUCCEEDED"})
        if path.endswith("/cloud-execution-runs"):
            return httpx.Response(201, json={"id": "run-1"})
        return httpx.Response(200, json={"ok": True, "path": path})


def _client(recorder: Recorder) -> ProductApiClient:
    return ProductApiClient("https://api.example.test", "token", httpx.Client(transport=httpx.MockTransport(recorder)))


def _run(argv: list[str], recorder: Recorder):
    return cli.run(cli._parser().parse_args(argv), _client(recorder))


def test_a_plan_starts_as_the_web_app_starts_it():
    recorder = Recorder()
    _run(["start-plan", "--project-id", "p-1", "--connection-id", "c-1", "--repository-url",
          "https://github.com/acme/site", "--prompt", "A small static site for our docs.", "--monthly-budget-usd", "10"],
         recorder)
    methods = [(method, path) for method, path, *_ in recorder.calls]
    assert methods == [("GET", "/api/v1/cloud-connections/c-1/inventory-snapshots"),
                       ("GET", "/api/v1/projects/p-1/repository-discovery"), ("POST", "/api/v1/intents"),
                       ("POST", "/api/v1/intents/intent-1/plans"), ("POST", "/api/v1/deployment-plans/plan-1/customer-review")]
    intent = recorder.calls[2]
    assert intent[2]["source_repository"] == "https://github.com/acme/site"
    assert "monthly budget USD=10" in intent[2]["prompt"]
    assert intent[3]["idempotency-key"].startswith("cli-") and intent[2]["idempotency_key"] == intent[3]["idempotency-key"]


def test_decisions_packaging_and_plans_carry_the_revisions_exact_digest():
    recorder = Recorder()
    _run(["decide-revision", "--revision-id", "rev-1", "--decision", "APPROVED"], recorder)
    _run(["package-source", "--revision-id", "rev-1"], recorder)
    _run(["request-generated-plan", "--revision-id", "rev-1", "--destroy"], recorder)
    posts = [(path, body, headers) for method, path, body, headers in recorder.calls if method == "POST"]
    assert posts[0][:2] == ("/api/v1/customer-plan-revisions/rev-1/decisions",
                            {"decision": "APPROVED", "content_digest": "d" * 64})
    assert posts[1][1] == {"content_digest": "d" * 64, "expected_account_id": "123456789012",
                           "expected_region": "us-east-1", "mode": "AUTHENTICATED_SERVERLESS_CERTIFICATION",
                           "serverless_operation": "build-artifact"}
    assert posts[2][:2] == ("/api/v1/cloud-execution-runs/run-1/execute",
                            {"content_digest": "d" * 64, "confirmation": "RUN_SERVERLESS_CERTIFICATION_PHASE"})
    assert posts[3][:2] == ("/api/v1/customer-plan-revisions/rev-1/generated-plan-runs",
                            {"content_digest": "d" * 64, "mode": "destroy"})
    assert posts[3][2]["idempotency-key"].startswith("cli-")


def test_apply_sends_the_approved_digest_and_the_snapshot_choice():
    recorder = Recorder()
    _run(["apply-generated-plan", "--artifact-id", "a-1", "--manifest-sha256", "m" * 64,
          "--database-final-snapshot", "DISCARD"], recorder)
    assert recorder.calls[0][:3] == ("POST", "/api/v1/generated-plan-artifacts/a-1/apply",
                                     {"manifest_sha256": "m" * 64, "database_final_snapshot": "DISCARD"})
    assert recorder.calls[0][3]["idempotency-key"].startswith("cli-")  # the API requires one


def test_a_secret_is_read_from_standard_input_never_from_an_argument(monkeypatch):
    recorder = Recorder()
    monkeypatch.setattr("sys.stdin", io.StringIO("s3cr3t\n"))
    _run(["set-secret", "--project-id", "p-1", "--name", "API_KEY"], recorder)
    assert recorder.calls[0][:3] == ("PUT", "/api/v1/projects/p-1/app-settings/secrets/API_KEY", {"value": "s3cr3t"})
    with pytest.raises(SystemExit):
        cli._parser().parse_args(["set-secret", "--project-id", "p-1", "--name", "API_KEY", "--value", "x"])


def test_variables_are_name_value_pairs():
    recorder = Recorder()
    _run(["set-variables", "--project-id", "p-1", "APP_MODE=live", "GREETING=a=b"], recorder)
    assert recorder.calls[0][2] == {"variables": {"APP_MODE": "live", "GREETING": "a=b"}}
    with pytest.raises(SystemExit):
        _run(["set-variables", "--project-id", "p-1", "broken"], recorder)


def test_projects_are_listed_with_their_ids_and_newest_work():
    def answer(request: httpx.Request) -> httpx.Response:
        assert request.url.raw_path.decode() == "/api/v1/workspace/plan-history?offset=10&limit=10"
        runs = {"items": [{"id": n} for n in range(5)]}
        return httpx.Response(200, json={"total_projects": 11, "projects": [
            {"project": {"id": "p-1", "name": "site"}, "revisions": runs, "plan_runs": runs, "apply_runs": []}]})

    client = ProductApiClient("https://api.example.test", "token", httpx.Client(transport=httpx.MockTransport(answer)))
    listed = cli.run(cli._parser().parse_args(["projects", "--offset", "10"]), client)
    assert listed["total_projects"] == 11
    assert listed["projects"][0]["id"] == "p-1" and listed["projects"][0]["newest_apply_runs"] == []
    assert len(listed["projects"][0]["newest_plan_runs"]) == 3


def test_activity_is_read_a_page_at_a_time():
    recorder = Recorder()
    _run(["get-audit-events"], recorder)
    _run(["get-audit-events", "--limit", "5", "--cursor", "e-1"], recorder)
    _run(["get-audit-events", "--environment-id", "env-1"], recorder)
    assert [path for _, path, *_ in recorder.calls] == [
        "/api/v1/workspace/activity?limit=50", "/api/v1/workspace/activity?limit=5&cursor=e-1",
        "/api/v1/audit-events?environment_id=env-1"]


def test_status_reads_plan_and_apply_runs_for_the_revision():
    recorder = Recorder()
    _run(["lifecycle-status", "--project-id", "p-1", "--revision-id", "rev-1"], recorder)
    assert [path for _, path, *_ in recorder.calls] == [
        "/api/v1/projects/p-1/generated-plan-runs?revision_id=rev-1&limit=10",
        "/api/v1/projects/p-1/generated-plan-apply-runs?revision_id=rev-1&limit=10",
        "/api/v1/customer-plan-revisions/rev-1"]


def test_an_api_refusal_is_a_message_and_exit_code_not_a_traceback(monkeypatch, capsys):
    def refuse(request):
        return httpx.Response(409, json={"detail": "role_update_required: update the stack"})

    monkeypatch.setattr(cli, "resolve_token", lambda token, api_url: "token")
    original = cli.ProductApiClient
    monkeypatch.setattr(cli, "ProductApiClient", lambda url, token: original(
        url, token, httpx.Client(transport=httpx.MockTransport(refuse))))
    assert cli.main(["--api-url", "https://api.example.test", "get-settings", "--project-id", "p-1"]) == 1
    assert "role_update_required" in capsys.readouterr().err


def test_the_mcp_server_drives_the_lifecycle_but_cannot_approve_a_plan_or_take_a_secret():
    names = {tool["name"] for tool in mcp.TOOL_DEFINITIONS}
    assert {"create_project", "start_plan", "package_source", "request_generated_plan", "preflight_generated_plan",
            "apply_generated_plan", "lifecycle_status", "set_variables", "set_spend_limit"} <= names
    assert "approve_generated_plan" not in names and not any("secret" in name for name in names)
    recorder = Recorder()
    server = mcp.davdeployMcp(_client(recorder))
    server.call_tool("request_generated_plan", {"revision_id": "rev-1"})
    server.call_tool("apply_generated_plan", {"artifact_id": "a-1", "manifest_sha256": "m" * 64})
    posts = [(path, body) for method, path, body, _ in recorder.calls if method == "POST"]
    assert posts == [("/api/v1/customer-plan-revisions/rev-1/generated-plan-runs", {"content_digest": "d" * 64, "mode": "apply"}),
                     ("/api/v1/generated-plan-artifacts/a-1/apply", {"manifest_sha256": "m" * 64})]
    response = mcp.handle_request(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                           "params": {"name": "get_settings", "arguments": {"project_id": "p-1"}}})
    assert json.loads(response["result"]["content"][0]["text"])["path"] == "/api/v1/projects/p-1/app-settings"


def test_the_mcp_server_uses_the_cli_session_when_no_token_is_set(monkeypatch):
    monkeypatch.delenv("DAVDEPLOY_TOKEN", raising=False)
    seen = {}
    monkeypatch.setattr(mcp, "resolve_token", lambda token, api_url: seen.setdefault("url", api_url) and "token")
    monkeypatch.setenv("DAVDEPLOY_API_URL", "https://api.example.test")
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert mcp.main() == 0 and seen["url"] == "https://api.example.test"


def test_the_health_check_path_is_set_from_the_cli_and_mcp():
    recorder = Recorder()
    _run(["set-health-path", "--project-id", "p-1", "--path", "/home"], recorder)
    _run(["set-health-path", "--project-id", "p-1"], recorder)
    mcp.davdeployMcp(_client(recorder)).call_tool("set_health_path", {"project_id": "p-1", "health_path": "/up"})
    assert [(method, path, body) for method, path, body, _ in recorder.calls] == [
        ("PUT", "/api/v1/projects/p-1/app-settings/health-path", {"health_path": "/home"}),
        ("PUT", "/api/v1/projects/p-1/app-settings/health-path", {"health_path": None}),
        ("PUT", "/api/v1/projects/p-1/app-settings/health-path", {"health_path": "/up"})]


def test_the_first_plan_in_a_new_region_discovers_it_first(monkeypatch):
    from davdeploy import lifecycle_client

    monkeypatch.setattr(lifecycle_client.time, "sleep", lambda _: None)
    recorder = Recorder()
    _run(["start-plan", "--project-id", "p-1", "--connection-id", "c-1", "--repository-url",
          "https://github.com/acme/site", "--prompt", "Our docs site.", "--region", "eu-west-1",
          "--workload", "Static website"], recorder)
    methods = [(method, path) for method, path, *_ in recorder.calls][:3]
    assert methods == [("GET", "/api/v1/cloud-connections/c-1/inventory-snapshots"),
                       ("POST", "/api/v1/cloud-connections/c-1/aws-verify"),
                       ("GET", "/api/v1/cloud-connections/c-1/aws-verification-jobs/job-1")]
    assert recorder.calls[1][2] == {"region": "eu-west-1"}
    assert "workload=Static website" in next(body for _, path, body, _ in recorder.calls
                                             if path == "/api/v1/intents")["prompt"]


def test_a_failed_region_discovery_stops_the_plan():
    from davdeploy import lifecycle_client

    class Failing:
        def request(self, method, path, payload=None, **_):
            if path.endswith("/inventory-snapshots"):
                return []
            return {"id": "job-1", "state": "FAILED", "error": "AccessDenied"}

    with pytest.raises(RuntimeError, match="discovering eu-west-1 failed: AccessDenied"):
        lifecycle_client.ensure_region_inventory(Failing(), "c-1", "eu-west-1", sleep=lambda _: None)


def test_the_live_service_is_read_from_the_cli_and_mcp():
    recorder = Recorder()
    _run(["operations", "--project-id", "p-1"], recorder)
    _run(["operations", "--project-id", "p-1", "--hours", "6"], recorder)
    mcp.davdeployMcp(_client(recorder)).call_tool("get_operations", {"project_id": "p-1", "hours": 48})
    assert [(method, path) for method, path, _, _ in recorder.calls] == [
        ("GET", "/api/v1/projects/p-1/operations?hours=24"),
        ("GET", "/api/v1/projects/p-1/operations?hours=6"),
        ("GET", "/api/v1/projects/p-1/operations?hours=48")]


def test_a_rollback_is_requested_from_the_cli_and_mcp_with_an_idempotency_key():
    recorder = Recorder()
    _run(["rollback", "--project-id", "p-1"], recorder)
    mcp.davdeployMcp(_client(recorder)).call_tool("rollback", {"project_id": "p-1"})
    assert [(method, path) for method, path, _, _ in recorder.calls] == [
        ("POST", "/api/v1/projects/p-1/rollback"), ("POST", "/api/v1/projects/p-1/rollback")]
    assert all(headers["idempotency-key"].startswith("cli-") for *_, headers in recorder.calls)


def test_the_mcp_server_uses_the_current_signed_in_token_on_every_call(monkeypatch):
    import io

    from davdeploy import mcp

    tokens, used = iter(("at-start", "first-call", "an-hour-later")), []

    class Client:
        def __init__(self, api_url, token):
            self.token = token

        def request(self, method, path, payload=None, **kwargs):
            used.append(self.token())
            return {"id": "p-1"}

    monkeypatch.delenv("DAVDEPLOY_TOKEN", raising=False)
    monkeypatch.setattr(mcp, "resolve_token", lambda _explicit, *, api_url: next(tokens))
    monkeypatch.setattr(mcp, "ProductApiClient", Client)
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "get_plan", "arguments": {"plan_id": "p-1"}}}
    import json as _json
    monkeypatch.setattr(mcp.sys, "stdin", io.StringIO((_json.dumps(call) + "\n") * 2))
    monkeypatch.setattr(mcp.sys, "stdout", io.StringIO())
    assert mcp.main() == 0
    assert used == ["first-call", "an-hour-later"]


def test_the_permission_check_is_started_then_awaited_like_the_web_app_does():
    from davdeploy import lifecycle_client

    answers = iter([{"status": "QUEUED"}, {"status": "RUNNING"}, {"status": "PASSED", "blocker": None}])
    calls = []

    def recorder(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        return httpx.Response(202 if request.method == "POST" else 200, json=next(answers))

    slept = []
    result = lifecycle_client.preflight(_client(recorder), "artifact-1", sleep=slept.append)
    path = "/api/v1/generated-plan-artifacts/artifact-1/permission-preflight"
    assert calls == [("POST", path), ("GET", path), ("GET", path)]
    assert result == {"status": "PASSED", "blocker": None} and slept == [3, 3]
