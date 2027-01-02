"""Connecting an account, and changing a plan's requirements, from the CLI and MCP as the web app does."""

from __future__ import annotations

import json
import os
import stat

import httpx
import pytest
from davdeploy import cli, lifecycle_client, mcp
from davdeploy.client import ProductApiClient

LINK = "https://console.aws.amazon.com/cloudformation/home#/stacks/quickcreate?param_ExternalId=never-print-me"


class Account:
    """A fake API holding an account's connections."""

    def __init__(self, connections=()):
        self.connections = [dict(item) for item in connections]
        self.calls: list[tuple[str, str, dict | None]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        path = request.url.path
        self.calls.append((request.method, path, body))
        if path == "/api/v1/cloud-connections" and request.method == "GET":
            return httpx.Response(200, json=self.connections)
        if path == "/api/v1/cloud-connections" and request.method == "POST":
            self.connections.append({"id": "c-new", "account_id": None, "setup_state": "NEW"})
            return httpx.Response(201, json={"id": "c-new"})
        if path.endswith("/aws-quick-create"):
            return httpx.Response(200, json={"quick_create_url": LINK})
        if path.endswith("/aws-verify"):
            return httpx.Response(202, json={"id": "job-1", "state": "QUEUED"})
        if "/aws-verification-jobs/" in path:
            return httpx.Response(200, json={"id": "job-1", "state": "SUCCEEDED"})
        if path.startswith("/api/v1/cloud-connections/") and request.method == "GET":
            return httpx.Response(200, json={"id": "c-1", "account_id": "123456789012", "setup_state": "VERIFIED",
                                             "plan_role_setup_state": "PROFILE_VERIFIED"})
        if request.method == "DELETE":
            return httpx.Response(204)
        if path == "/api/v1/customer-plan-revisions/rev-1":
            return httpx.Response(200, json={"id": "rev-1", "plan_id": "plan-1", "content_digest": "d" * 64})
        return httpx.Response(201, json={"id": "rev-2", "path": path})

    def posts(self):
        return [(path, body) for method, path, body in self.calls if method == "POST"]


def _client(account: Account) -> ProductApiClient:
    return ProductApiClient("https://api.example.test", "token", httpx.Client(transport=httpx.MockTransport(account)))


def _cli(argv, account):
    return cli.run(cli._parser().parse_args(argv), _client(account))


def test_connecting_saves_the_setup_link_readable_only_by_you_and_never_prints_it(tmp_path):
    account = Account()
    result = _cli(["connect-account", "--account-id", "123456789012", "--acknowledge-deploy-role",
                   "--directory", str(tmp_path)], account)
    assert account.posts() == [
        ("/api/v1/cloud-connections", {"display_name": "AWS account 123456789012", "provider": "aws"}),
        ("/api/v1/cloud-connections/c-new/aws-quick-create",
         {"account_id": "123456789012", "access_mode": "connect", "acknowledge_administrator_access": False,
          "acknowledge_nova_apply_role_setup": True}),
    ]
    path = result["setup_link_path"]
    with open(path) as handle:
        assert handle.read().strip() == LINK
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert "never-print-me" not in json.dumps(result)


def test_connecting_needs_the_deploy_role_acknowledged_as_in_the_web_app(tmp_path):
    account = Account()
    with pytest.raises(ValueError, match="deploy role"):
        _cli(["connect-account", "--account-id", "123456789012", "--directory", str(tmp_path)], account)
    assert all(not path.endswith("/aws-quick-create") for path, _ in account.posts())
    assert not list(tmp_path.iterdir())


def test_an_account_keeps_one_connection():
    verified = Account([{"id": "c-1", "account_id": "123456789012", "setup_state": "VERIFIED"}])
    result = lifecycle_client.connect_account(_client(verified), "123456789012", acknowledge_deploy_role=True)
    assert result["already_connected"] and result["connection_id"] == "c-1" and verified.posts() == []

    unfinished = Account([{"id": "c-2", "account_id": "123456789012", "setup_state": "SETUP_LINK_GENERATED"}])
    result = lifecycle_client.connect_account(_client(unfinished), "123456789012", acknowledge_deploy_role=True,
                                              directory=os.environ.get("TMPDIR", "/tmp"))
    os.remove(result["setup_link_path"])
    # The unfinished connection gets a fresh link; no second connection is created.
    assert [path for path, _ in unfinished.posts()] == ["/api/v1/cloud-connections/c-2/aws-quick-create"]


def test_an_account_with_two_connections_answers_with_the_one_that_can_plan():
    account = Account([
        {"id": "c-discovery", "account_id": "123456789012", "setup_state": "VERIFIED",
         "plan_role_setup_state": "NOT_CONFIGURED"},
        {"id": "c-planning", "account_id": "123456789012", "setup_state": "VERIFIED",
         "plan_role_setup_state": "PROFILE_VERIFIED"},
    ])
    result = lifecycle_client.connect_account(_client(account), "123456789012", acknowledge_deploy_role=True)
    assert result["connection_id"] == "c-planning" and account.posts() == []


def test_a_role_update_link_is_saved_for_the_connections_account(tmp_path):
    account = Account()
    result = _cli(["connection-setup-link", "--connection-id", "c-1", "--access-mode", "plan-only",
                   "--directory", str(tmp_path)], account)
    assert account.posts() == [("/api/v1/cloud-connections/c-1/aws-quick-create",
                                {"account_id": "123456789012", "access_mode": "plan-only",
                                 "acknowledge_administrator_access": False, "acknowledge_nova_apply_role_setup": False})]
    assert result["setup_link_path"].endswith("davdeploy-plan-only-c-1.url")


def test_verifying_polls_the_job_and_reports_the_roles(monkeypatch):
    monkeypatch.setattr(lifecycle_client.time, "sleep", lambda _: None)
    account = Account()
    result = _cli(["verify-connection", "--connection-id", "c-1", "--region", "eu-west-1"], account)
    assert account.posts() == [("/api/v1/cloud-connections/c-1/aws-verify", {"region": "eu-west-1"})]
    assert result["verification"]["state"] == "SUCCEEDED"
    assert result["connection"]["plan_role_setup_state"] == "PROFILE_VERIFIED"


def test_connections_are_listed_without_anything_secret():
    account = Account([{"id": "c-1", "account_id": "123456789012", "setup_state": "VERIFIED", "external_id": "x"}])
    listed = _cli(["connections"], account)
    assert listed[0]["id"] == "c-1" and "external_id" not in listed[0]


def test_the_cli_disconnects_but_the_mcp_server_cannot():
    account = Account()
    result = _cli(["disconnect-connection", "--connection-id", "c-1"], account)
    assert ("DELETE", "/api/v1/cloud-connections/c-1", None) in account.calls and result["disconnected"]
    names = {tool["name"] for tool in mcp.TOOL_DEFINITIONS}
    assert not any("disconnect" in name for name in names)
    assert {"list_connections", "connect_account", "connection_setup_link", "verify_connection",
            "migrate_connection", "complete_connection_migration", "revise_requirements",
            "get_custom_domain"} <= names


def test_requirements_change_as_change_requirements_does():
    account = Account()
    _cli(["revise-requirements", "--revision-id", "rev-1", "--monthly-budget-usd", "40", "--no-public-access",
          "--custom-domain", "www.example.com"], account)
    assert account.posts() == [("/api/v1/customer-plans/plan-1/constraint-revisions",
                                {"monthly_budget_usd": 40, "public_access": False,
                                 "custom_domain": "www.example.com"})]
    # "" removes the domain; nothing to change is refused before any request.
    removed = Account()
    lifecycle_client.revise_requirements(_client(removed), "rev-1", custom_domain="")
    assert removed.posts()[0][1] == {"custom_domain": ""}
    with pytest.raises(ValueError):
        lifecycle_client.revise_requirements(_client(Account()), "rev-1")


def test_the_mcp_server_connects_migrates_and_changes_requirements(tmp_path):
    account = Account()
    server = mcp.davdeployMcp(_client(account))
    connected = server.call_tool("connect_account", {"account_id": "123456789012", "acknowledge_deploy_role": True,
                                                     "directory": str(tmp_path)})
    assert "never-print-me" not in json.dumps(connected)
    server.call_tool("revise_requirements", {"revision_id": "rev-1", "custom_domain": "docs.example.com"})
    server.call_tool("get_custom_domain", {"revision_id": "rev-1"})
    server.call_tool("complete_connection_migration", {"connection_id": "c-1"})
    paths = [(method, path) for method, path, _ in account.calls]
    assert ("POST", "/api/v1/customer-plans/plan-1/constraint-revisions") in paths
    assert ("GET", "/api/v1/customer-plan-revisions/rev-1/custom-domain") in paths
    assert ("POST", "/api/v1/cloud-connections/c-1/one-stack-migration/complete") in paths


def test_a_refused_connection_is_a_message_not_a_traceback(monkeypatch, capsys):
    monkeypatch.setattr(cli, "resolve_token", lambda token, api_url: "token")
    original = cli.ProductApiClient
    monkeypatch.setattr(cli, "ProductApiClient", lambda url, token: original(
        url, token, httpx.Client(transport=httpx.MockTransport(Account()))))
    assert cli.main(["--api-url", "https://api.example.test", "--token", "token", "connect-account", "--account-id", "123456789012"]) == 1
    assert "deploy role" in capsys.readouterr().err
