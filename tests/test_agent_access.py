"""An AI app or the CLI acting for a person: sign-in, limits, and taking the access back."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from davdeploy import agent_access, agent_clients, agent_grants
from davdeploy import main as app_main
from davdeploy.db import AuroraDatabaseUnavailable, SessionLocal
from davdeploy.hosted_mcp_tools import HOSTED_TOOLS
from davdeploy.models import AgentGrant, AgentToken, AuditEvent, ProductUser
from davdeploy.security import issue_local_token
from fastapi.testclient import TestClient
from sqlalchemy import select

VERIFIER = "v" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")
APP_RETURN = "https://app.example.com/callback"
MODERN = "2026-07-28"


@pytest.fixture(scope="module")
def client():
    with TestClient(app_main.app) as value:
        yield value


@pytest.fixture(autouse=True)
def _addresses(monkeypatch):
    monkeypatch.setenv("DAVDEPLOY_FRONTEND_ORIGIN", "https://davdeploy.tech")
    monkeypatch.delenv("DAVDEPLOY_PUBLIC_API_URL", raising=False)


def _person(name="founder"):
    return {"Authorization": f"Bearer {issue_local_token(name)}"}


def _register(client, uri=APP_RETURN):
    return client.post("/oauth/register", json={"client_name": "Example app", "redirect_uris": [uri]}).json()["client_id"]


def _request(client_id, uri=APP_RETURN, **changes):
    return {"client_id": client_id, "redirect_uri": uri, "response_type": "code", "code_challenge": CHALLENGE,
            "code_challenge_method": "S256", "state": "s-1", **changes}


def _approve(client, client_id, uri=APP_RETURN, scopes=(), person="founder", **changes):
    reply = client.post("/api/v1/agent-access/decisions", headers=_person(person), json={
        "request": _request(client_id, uri, **changes), "approve": True, "scopes": list(scopes)})
    assert reply.status_code == 200, reply.text
    return parse_qs(urlsplit(reply.json()["redirect_to"]).query)


def _exchange(client, client_id, code, uri=APP_RETURN, **changes):
    return client.post("/oauth/token", data={"grant_type": "authorization_code", "client_id": client_id, "code": code,
                                             "redirect_uri": uri, "code_verifier": VERIFIER, **changes})


def _connect(client, scopes=(agent_grants.PLAN,), person="founder"):
    client_id = _register(client)
    pair = _exchange(client, client_id, _approve(client, client_id, scopes=scopes, person=person)["code"][0]).json()
    return client_id, pair


def _connect_cli(client, person="founder"):
    uri = "http://127.0.0.1:53111/callback"
    code = _approve(client, "davdeploy-cli", uri, person=person)["code"][0]
    return _exchange(client, "davdeploy-cli", code, uri).json()


def _refresh(client, client_id, token):
    return client.post("/oauth/token", data={"grant_type": "refresh_token", "client_id": client_id,
                                             "refresh_token": token})


def _rpc(client, token, method, params=None, headers=None):
    return client.post("/mcp", headers={"Authorization": f"Bearer {token}", **(headers or {})},
                       json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


def _call(client, token, name, arguments=None):
    return _rpc(client, token, "tools/call", {"name": name, "arguments": arguments or {}})


def _text(reply):
    assert reply.status_code == 200, reply.text
    return reply.json()["result"]["content"][0]["text"]


# --- Discovery ---


def test_an_app_finds_sign_in_from_the_first_refusal(client):
    refused = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert refused.status_code == 401
    assert ('resource_metadata="https://api.davdeploy.tech/.well-known/oauth-protected-resource/mcp"'
            in refused.headers["www-authenticate"])
    resource = client.get("/.well-known/oauth-protected-resource/mcp").json()
    assert resource["resource"] == "https://api.davdeploy.tech/mcp"
    server = client.get("/.well-known/oauth-authorization-server").json()
    assert resource["authorization_servers"] == [server["issuer"]] == ["https://api.davdeploy.tech"]
    assert server["authorization_endpoint"] == "https://davdeploy.tech/authorize"
    assert server["code_challenge_methods_supported"] == ["S256"]
    assert server["client_id_metadata_document_supported"] and "none" in server["token_endpoint_auth_methods_supported"]


def test_connecting_does_not_wake_the_database(client, monkeypatch):
    _, pair = _connect(client)

    def asleep():
        raise AuroraDatabaseUnavailable("database is resuming")

    monkeypatch.setattr(app_main, "ensure_aurora_ready", asleep)
    monkeypatch.setattr(agent_access, "ensure_aurora_ready", asleep)
    monkeypatch.setattr(agent_access, "SessionLocal", lambda: pytest.fail("the database was opened"))
    for path in agent_access.METADATA_PATHS:
        assert client.get(path).status_code == 200
    _register(client)
    token = pair["access_token"]
    assert _rpc(client, token, "initialize", {"protocolVersion": "2025-06-18"}).status_code == 200
    assert len(_rpc(client, token, "tools/list").json()["result"]["tools"]) == len(HOSTED_TOOLS)
    assert _rpc(client, "dvda_1_old", "tools/list").status_code == 401
    waking = _call(client, token, "list_projects")
    assert waking.json()["result"]["isError"] and "waking up" in _text(waking)


# --- Sign-in ---


def test_the_whole_sign_in(client):
    _, pair = _connect(client)
    assert pair["token_type"] == "Bearer" and 3500 < pair["expires_in"] <= 3600
    assert pair["scope"].split() == [agent_grants.READ, agent_grants.PLAN]
    assert json.loads(_text(_call(client, pair["access_token"], "list_projects")))["total_projects"] >= 0
    with SessionLocal() as db:
        stored = {row.token_digest for row in db.scalars(select(AgentToken))}
        assert pair["access_token"] not in stored and pair["refresh_token"] not in stored
        assert hashlib.sha256(pair["refresh_token"].encode()).hexdigest() in stored
        actions = {row.action for row in db.scalars(select(AuditEvent))}
        assert "agent_access.approved" in actions


def test_the_reply_names_this_service_and_keeps_the_state(client):
    values = _approve(client, _register(client))
    assert values["iss"] == ["https://api.davdeploy.tech"] and values["state"] == ["s-1"]


def test_declining_gives_no_code(client):
    reply = client.post("/api/v1/agent-access/decisions", headers=_person(), json={
        "request": _request(_register(client)), "approve": False})
    values = parse_qs(urlsplit(reply.json()["redirect_to"]).query)
    assert values["error"] == ["access_denied"] and "code" not in values


@pytest.mark.parametrize("change", [
    {"redirect_uri": "https://evil.example/callback"}, {"response_type": "token"}, {"code_challenge_method": "plain"},
    {"code_challenge": "short"}, {"resource": "https://api.davdeploy.tech/cli"}, {"resource": "https://other.example"},
    {"client_id": "unknown"}, {"client_id": "reg_bm90anNvbg"},
])
def test_a_bad_request_is_shown_and_never_redirected(client, change):
    request = _request(_register(client)) | change
    for path, body in (("requests", request), ("decisions", {"request": request, "approve": True})):
        reply = client.post(f"/api/v1/agent-access/{path}", headers=_person(), json=body)
        assert reply.status_code == 422 and "redirect_to" not in reply.json()


@pytest.mark.parametrize("change", [
    {"code_verifier": "w" * 64}, {"redirect_uri": "https://app.example.com/other"}, {"client_id": "davdeploy-cli"},
    {"code": "dvdc_guess"},
])
def test_a_code_works_only_for_the_app_that_asked(client, change):
    client_id = _register(client)
    code = _approve(client, client_id)["code"][0]
    form = {"grant_type": "authorization_code", "client_id": client_id, "code": code, "redirect_uri": APP_RETURN,
            "code_verifier": VERIFIER} | change
    reply = client.post("/oauth/token", data=form)
    assert reply.status_code == 400 and reply.json()["error"] == "invalid_grant"


def test_a_code_used_twice_ends_the_access_it_gave(client):
    client_id = _register(client)
    code = _approve(client, client_id)["code"][0]
    pair = _exchange(client, client_id, code).json()
    assert _exchange(client, client_id, code).status_code == 400
    assert _call(client, pair["access_token"], "list_projects").status_code == 401
    assert _refresh(client, client_id, pair["refresh_token"]).status_code == 400


def test_an_expired_code_is_refused(client, monkeypatch):
    monkeypatch.setattr(agent_grants, "CODE_LIFETIME", timedelta(seconds=-1))
    client_id = _register(client)
    assert _exchange(client, client_id, _approve(client, client_id)["code"][0]).status_code == 400


def test_a_refresh_token_changes_and_an_old_one_ends_the_grant(client, monkeypatch):
    client_id, pair = _connect(client)
    second = _refresh(client, client_id, pair["refresh_token"]).json()
    assert second["refresh_token"] != pair["refresh_token"]
    # The same token again at once is an app that lost the reply.
    assert _refresh(client, client_id, pair["refresh_token"]).status_code == 200
    monkeypatch.setattr(agent_grants, "REFRESH_RETRY", timedelta(seconds=-1))
    assert _refresh(client, client_id, pair["refresh_token"]).status_code == 400
    assert _refresh(client, client_id, second["refresh_token"]).status_code == 400
    assert _call(client, second["access_token"], "list_projects").status_code == 401


def test_a_repeated_form_field_is_refused(client):
    reply = client.post("/oauth/token", content="grant_type=refresh_token&grant_type=authorization_code")
    assert reply.status_code == 400 and reply.json()["error"] == "invalid_request"


# --- Which apps ---


@pytest.mark.parametrize("uri", [
    "javascript:alert(1)", "data:text/html,x", "http://evil.example/cb", "file:///etc/passwd", "https://a.example/#x",
    "https://user:pw@a.example/", "https://a.example/\nx", "//a.example", "myapp://x/y",
])
def test_an_unsafe_return_address_cannot_be_registered(client, uri):
    reply = client.post("/oauth/register", json={"redirect_uris": [uri]})
    assert reply.status_code == 400


def test_an_app_on_this_computer_may_pick_its_port():
    known = agent_clients.AgentClient("x", "x", "", ("http://localhost/callback",))
    assert agent_clients.redirect_allowed(known, "http://localhost:3118/callback")
    assert not agent_clients.redirect_allowed(known, "http://localhost:3118/other")
    assert not agent_clients.redirect_allowed(known, "http://127.0.0.1:3118/callback")
    web = agent_clients.AgentClient("x", "x", "", ("https://a.example/callback",))
    assert not agent_clients.redirect_allowed(web, "https://a.example:444/callback")


def test_an_app_described_by_its_address(client, monkeypatch):
    address = "https://ai.example.com/oauth/client"
    document = {"client_id": address, "client_name": "Good\u202e app", "redirect_uris": [APP_RETURN]}
    monkeypatch.setattr(agent_clients, "_documents", {})
    monkeypatch.setattr(agent_clients, "_fetch_document", lambda url: document)
    shown = client.post("/api/v1/agent-access/requests", headers=_person(), json=_request(address)).json()
    assert (shown["client_name"], shown["client_host"]) == ("Good app", "ai.example.com")
    assert [item["name"] for item in shown["scopes"] if item["requested"]] == list(agent_grants.DEFAULT_MCP_SCOPES)
    monkeypatch.setattr(agent_clients, "_documents", {})
    document["client_id"] = "https://other.example/client"
    assert client.post("/api/v1/agent-access/requests", headers=_person(), json=_request(address)).status_code == 422


@pytest.mark.parametrize("address", ["10.0.0.5", "127.0.0.1", "169.254.169.254", "::1", "fd00::1"])
def test_an_app_cannot_point_the_server_at_a_private_address(monkeypatch, address):
    monkeypatch.setattr(agent_clients.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (address, 443))])
    with pytest.raises(agent_clients.ClientError, match="public address"):
        agent_clients._fetch_document("https://internal.example/client")


@pytest.mark.parametrize("url", ["https://a.example/", "https://a.example:8443/x", "https://localhost/x",
                                 "https://a.example/../x", "https://u@a.example/x", "http://a.example/x"])
def test_an_app_address_must_be_plain(url):
    with pytest.raises(agent_clients.ClientError):
        agent_clients._document_url(url)


def test_an_unverified_app_is_shown_as_unverified(client):
    shown = client.post("/api/v1/agent-access/requests", headers=_person(), json=_request(_register(client))).json()
    assert shown["client_host"] is None and shown["returns_to"] == "app.example.com"


# --- What an app may do ---


def test_no_tool_approves_takes_a_secret_or_removes_an_account():
    names = " ".join(HOSTED_TOOLS)
    for word in ("approve", "decide", "secret", "disconnect", "migrate", "connect_account", "setup_link"):
        assert word not in names
    assert not {"set_push_deploy", "disable_push_deploy", "set_spend_limit"} & set(HOSTED_TOOLS)
    assert {name for name, tool in HOSTED_TOOLS.items() if tool[0] == agent_grants.DEPLOY} == {
        "apply_generated_plan", "retry_apply_dispatch"}


def test_deploying_needs_its_own_permission(client):
    _, pair = _connect(client)
    arguments = {"artifact_id": "a", "manifest_sha256": "b" * 64}
    refused = _call(client, pair["access_token"], "apply_generated_plan", arguments)
    assert refused.status_code == 403 and "insufficient_scope" in refused.headers["www-authenticate"]
    _, pair = _connect(client, scopes=[agent_grants.DEPLOY])
    allowed = _call(client, pair["access_token"], "apply_generated_plan", arguments)
    assert allowed.json()["result"]["isError"] and "davdeploy API 4" in _text(allowed)


def test_a_read_only_app_cannot_create(client):
    _, pair = _connect(client, scopes=[])
    assert _call(client, pair["access_token"], "create_project",
                 {"name": "x", "repository_url": "https://github.com/acme/x"}).status_code == 403


def test_a_tool_keeps_to_the_persons_workspace(client):
    _, mine = _connect(client)
    _, other = _connect(client, person="other-tenant")
    made = json.loads(_text(_call(client, mine["access_token"], "create_project", {
        "name": f"agent-{uuid4().hex[:12]}", "repository_url": "https://github.com/acme/agent-made"})))
    assert made["id"] in _text(_call(client, mine["access_token"], "list_projects"))
    assert made["id"] not in _text(_call(client, other["access_token"], "list_projects"))
    assert _call(client, other["access_token"], "get_settings", {"project_id": made["id"]}).json()["result"]["isError"]


def test_an_id_cannot_reach_another_route(client):
    _, pair = _connect(client)
    reply = _call(client, pair["access_token"], "get_revision", {"revision_id": "../workspace/members"})
    assert reply.json()["result"]["isError"]


def test_removing_the_member_ends_access_at_once(client):
    _, pair = _connect(client)
    with SessionLocal() as db:
        user = db.scalar(select(ProductUser).where(ProductUser.subject == "user-founder"))
        user.subject = "user-removed"
        db.commit()
    try:
        assert _call(client, pair["access_token"], "list_projects").status_code == 401
    finally:
        with SessionLocal() as db:
            db.scalar(select(ProductUser).where(ProductUser.subject == "user-removed")).subject = "user-founder"
            db.commit()


def test_an_app_that_calls_too_often_is_slowed(client, monkeypatch):
    monkeypatch.setattr(agent_grants, "CALLS_PER_MINUTE", 2)
    _, pair = _connect(client)
    replies = [_call(client, pair["access_token"], "list_projects") for _ in range(3)]
    assert "isError" not in replies[1].json()["result"] and "Too many calls" in _text(replies[2])


def test_a_person_sees_and_disconnects_only_their_own_apps(client):
    _, pair = _connect(client)
    with SessionLocal() as db:
        digest = hashlib.sha256(pair["access_token"].encode()).hexdigest()
        grant_id = db.scalar(select(AgentToken).where(AgentToken.token_digest == digest)).grant_id
    path = f"/api/v1/agent-access/connections/{grant_id}"
    assert client.delete(path, headers=_person("administrator")).status_code == 404
    assert grant_id in {item["id"] for item in client.get("/api/v1/agent-access/connections", headers=_person()).json()}
    assert client.delete(path, headers=_person()).status_code == 204
    assert _call(client, pair["access_token"], "list_projects").status_code == 401
    assert grant_id not in {
        item["id"] for item in client.get("/api/v1/agent-access/connections", headers=_person()).json()}


def _grant_id(token):
    with SessionLocal() as db:
        digest = hashlib.sha256(token.encode()).hexdigest()
        return db.scalar(select(AgentToken).where(AgentToken.token_digest == digest)).grant_id


def _listed(client, grant_id):
    apps = client.get("/api/v1/agent-access/connections", headers=_person()).json()
    return next(item for item in apps if item["id"] == grant_id)


def test_a_person_changes_what_a_connected_app_may_do(client):
    client_id, pair = _connect(client)
    token, grant_id = pair["access_token"], _grant_id(pair["access_token"])
    path = f"/api/v1/agent-access/connections/{grant_id}"
    deploy = ("apply_generated_plan", {"artifact_id": "a", "manifest_sha256": "b" * 64})
    before = _listed(client, grant_id)
    assert [item["name"] for item in before["choices"]] == list(agent_grants.MCP_SCOPES)
    assert _call(client, token, *deploy).status_code == 403
    raised = client.put(path, headers=_person(), json={"scopes": [agent_grants.PLAN, agent_grants.DEPLOY]})
    assert raised.status_code == 204
    assert "davdeploy API 4" in _text(_call(client, token, *deploy))  # past the permission, to the missing plan
    assert client.put(path, headers=_person(), json={"scopes": []}).status_code == 204
    assert _call(client, token, *deploy).status_code == 403
    assert _call(client, token, "list_projects").status_code == 200  # reading always stays
    after = _listed(client, grant_id)
    assert [item["name"] for item in after["scopes"]] == [agent_grants.READ]
    assert after["expires_at"] == before["expires_at"]
    assert _refresh(client, client_id, pair["refresh_token"]).json()["scope"] == agent_grants.READ
    with SessionLocal() as db:
        events = list(db.scalars(select(AuditEvent).where(
            AuditEvent.action == "agent_access.changed", AuditEvent.entity_id == grant_id)))
    assert len(events) == 2


def test_only_the_person_on_the_website_changes_an_apps_permissions(client):
    _, pair = _connect(client)
    path = f"/api/v1/agent-access/connections/{_grant_id(pair['access_token'])}"
    wanted = {"scopes": [agent_grants.DEPLOY]}
    assert client.put(path, headers=_person("administrator"), json=wanted).status_code == 404
    assert client.put(path, headers={"Authorization": f"Bearer {pair['access_token']}"}, json=wanted).status_code == 401
    cli = {"Authorization": f"Bearer {_connect_cli(client)['access_token']}"}
    assert client.put(f"/cli{path}", headers=cli, json=wanted).status_code == 403
    assert client.put(path, headers=_person(), json={"scopes": [agent_grants.CLI]}).status_code == 422
    assert client.delete(path, headers=_person()).status_code == 204
    assert client.put(path, headers=_person(), json=wanted).status_code == 404


def test_the_clis_permission_is_fixed(client):
    grant_id = _grant_id(_connect_cli(client)["access_token"])
    assert _listed(client, grant_id)["choices"] == []
    assert client.put(f"/api/v1/agent-access/connections/{grant_id}", headers=_person(),
                      json={"scopes": [agent_grants.READ]}).status_code == 422


def test_an_approval_never_redeemed_is_not_listed(client):
    _approve(client, _register(client))
    with SessionLocal() as db:
        pending = {row.id for row in db.scalars(select(AgentGrant).where(AgentGrant.connected_at.is_(None)))}
    listed = {item["id"] for item in client.get("/api/v1/agent-access/connections", headers=_person()).json()}
    assert pending and not pending & listed


# --- The protocol ---


def _modern_meta():
    return {"_meta": {"io.modelcontextprotocol/protocolVersion": MODERN,
                      "io.modelcontextprotocol/clientCapabilities": {}}}


def test_the_current_protocol(client):
    token = _connect(client)[1]["access_token"]
    headers = {"MCP-Protocol-Version": MODERN, "Mcp-Method": "server/discover"}
    found = _rpc(client, token, "server/discover", _modern_meta(), headers).json()["result"]
    assert MODERN in found["supportedVersions"] and found["resultType"] == "complete" and "ttlMs" in found
    headers = {"MCP-Protocol-Version": MODERN, "Mcp-Method": "tools/call", "Mcp-Name": "list_projects"}
    params = {"name": "list_projects", "arguments": {}, **_modern_meta()}
    assert _rpc(client, token, "tools/call", params, headers).json()["result"]["resultType"] == "complete"
    wrong = _rpc(client, token, "tools/call", params, {**headers, "Mcp-Name": "get_settings"})
    assert wrong.status_code == 400 and wrong.json()["error"]["code"] == -32020
    headers["Mcp-Method"] = "ping"
    assert _rpc(client, token, "ping", _modern_meta(), headers).status_code == 404


def test_an_unknown_protocol_version_is_named(client):
    token = _connect(client)[1]["access_token"]
    meta = {"_meta": {"io.modelcontextprotocol/protocolVersion": "2030-01-01"}}
    reply = _rpc(client, token, "tools/list", meta, {"MCP-Protocol-Version": "2030-01-01"})
    assert reply.status_code == 400 and reply.json()["error"]["code"] == -32022


def test_the_earlier_protocol(client):
    token = _connect(client)[1]["access_token"]
    hello = _rpc(client, token, "initialize", {"protocolVersion": "2025-06-18"}).json()["result"]
    assert hello["protocolVersion"] == "2025-06-18" and "serverInfo" in hello
    note = client.post("/mcp", headers={"Authorization": f"Bearer {token}"},
                       json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert note.status_code == 202 and not note.content
    assert _rpc(client, token, "ping").json()["result"] == {}
    assert client.get("/mcp").status_code == 405


def test_bad_messages_and_web_pages_are_refused(client):
    token = _connect(client)[1]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/mcp", headers=headers, content="{").json()["error"]["code"] == -32700
    assert client.post("/mcp", headers=headers, json=[]).json()["error"]["code"] == -32600
    assert client.post("/mcp", headers=headers, content="x" * 300_000).status_code == 413
    assert _rpc(client, token, "ping", headers={"Origin": "http://evil.example"}).status_code == 403
    assert "not accepted" in _text(_call(client, token, "list_projects", {"directory": "/tmp"}))


# --- The CLI ---


def test_the_cli_uses_the_api_as_the_person(client):
    headers = {"Authorization": f"Bearer {_connect_cli(client)['access_token']}"}
    me = client.get("/cli/api/v1/me", headers=headers)
    assert me.status_code == 200 and me.json()["user"]["subject"] == "user-founder"
    made = client.post("/cli/api/v1/projects", headers=headers, json={
        "name": f"cli-{uuid4().hex[:12]}", "repository_url": "https://github.com/acme/cli-made"})
    assert made.status_code == 201
    assert client.get("/cli/api/v1/workspace/plan-history?limit=1", headers=headers).json()["projects"]
    assert client.get("/cli/api/v1/workspace/activity?limit=1", headers=headers).json()["items"]


@pytest.mark.parametrize("path", [
    "/api/v1/api-credentials", "/api/v1/workspace/members", "/api/v1/data-lifecycle",
    "/api/v1/agent-access/connections", "/api/v1/auth/local-login", "/mcp", "/metrics", "/cli/api/v1/me",
    "/api/v1/projects/../api-credentials", "/api/v1/projects/%2e%2e/api-credentials", "/api/v1/mexico",
])
def test_the_cli_cannot_reach_the_rest(client, path):
    headers = {"Authorization": f"Bearer {_connect_cli(client)['access_token']}"}
    assert client.get(f"/cli{path}", headers=headers).status_code in {403, 404}


def test_tokens_work_only_where_they_belong(client):
    cli = _connect_cli(client)["access_token"]
    mcp = _connect(client)[1]["access_token"]
    assert _call(client, cli, "list_projects").status_code == 401
    assert client.get("/cli/api/v1/me", headers={"Authorization": f"Bearer {mcp}"}).status_code == 401
    for token in (cli, mcp):
        assert client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert client.get("/cli/api/v1/me", headers=_person()).status_code == 401
    assert client.get("/api/v1/me", headers={"Authorization": "Delegated"}).status_code == 401


def test_signing_out_ends_the_cli_session(client):
    pair = _connect_cli(client)
    assert client.post("/oauth/revoke", data={"token": pair["refresh_token"]}).status_code == 200
    assert client.get("/cli/api/v1/me", headers={"Authorization": f"Bearer {pair['access_token']}"}).status_code == 401
    assert client.post("/oauth/revoke", data={"token": "unknown"}).status_code == 200
