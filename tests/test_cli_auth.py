"""Signing the CLI in through the browser, and keeping, refreshing and ending its session."""

from __future__ import annotations

import io
import json
import stat
import sys
import time
from contextlib import nullcontext
from types import SimpleNamespace
from urllib.parse import parse_qs, parse_qsl, urlsplit

import httpx
import pytest
from davdeploy import cli, cli_auth
from davdeploy import main as app_main
from davdeploy.client import ProductApiClient
from davdeploy.security import issue_local_token
from fastapi.testclient import TestClient

API = "https://api.davdeploy.tech"


@pytest.fixture(scope="module")
def api():
    with TestClient(app_main.app) as value:
        yield value


@pytest.fixture(autouse=True)
def _no_password_store(monkeypatch, tmp_path):
    """Never touch the real password store, and keep the session file in a temporary folder."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("DAVDEPLOY_FRONTEND_ORIGIN", "https://davdeploy.tech")
    monkeypatch.delenv("DAVDEPLOY_PUBLIC_API_URL", raising=False)
    monkeypatch.setattr(cli_auth, "_password_store", lambda: None)


@pytest.fixture
def hosted(monkeypatch, api):
    """The CLI talks to the real API code, in this process."""
    monkeypatch.setattr(cli_auth, "_http", lambda: nullcontext(api))
    monkeypatch.setattr(cli_auth, "ProductApiClient", lambda url, token: ProductApiClient(url, token, client=api))
    return api


def _decide(api, page, approve=True):
    """What the website does when the person presses a button: returns where the browser goes."""
    request = dict(parse_qsl(urlsplit(page).query))
    reply = api.post("/api/v1/agent-access/decisions", json={"request": request, "approve": approve, "scopes": []},
                     headers={"Authorization": f"Bearer {issue_local_token('founder')}"})
    assert reply.status_code == 200, reply.text
    return reply.json()["redirect_to"]


def _browser(monkeypatch, api, approve=True, change=lambda address: address):
    pages = []

    def open_page(page):
        pages.append(page)
        pages.append(httpx.get(change(_decide(api, page, approve))))
        return True

    monkeypatch.setattr(cli_auth.webbrowser, "open", open_page)
    return pages


def _session(**changes):
    return cli_auth.CliSession(**{"api_url": API, "access_token": "access", "refresh_token": "refresh",
                                  "expires_at": int(time.time()) + 3600, **changes})


def test_signing_in_through_the_browser_then_using_and_ending_it(monkeypatch, hosted, capsys):
    pages = _browser(monkeypatch, hosted)
    assert cli.main(["auth", "login"]) == 0
    shown = capsys.readouterr()
    result = json.loads(shown.out)
    assert result["signed_in"] is True and "session.json" in result["kept_in"]
    session = cli_auth.load_session()
    assert session and session.access_token not in shown.out + shown.err
    assert session.refresh_token not in shown.out + shown.err
    query = parse_qs(urlsplit(pages[0]).query)
    assert pages[0].startswith("https://davdeploy.tech/authorize?")
    assert query["resource"] == [f"{API}/cli"] and query["code_challenge_method"] == ["S256"]
    assert "Return to your terminal." in pages[1].text and pages[1].headers["cache-control"] == "no-store"

    assert cli.main(["auth", "status"]) == 0
    assert json.loads(capsys.readouterr().out)["signed_in"] is True
    client = ProductApiClient(cli_auth.request_url(None, API), session.access_token, client=hosted)
    assert isinstance(client.request("GET", "/api/v1/workspace/plan-history"), (list, dict))

    assert cli.main(["auth", "logout"]) == 0
    assert json.loads(capsys.readouterr().out) == {"signed_in": False}
    assert cli_auth.load_session() is None
    with pytest.raises(RuntimeError, match="401"):
        client.request("GET", "/api/v1/me")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no file modes")
def test_without_a_password_store_only_the_user_can_read_the_session():
    assert "only you can read it" in cli_auth._save_session(_session())
    assert stat.S_IMODE(cli_auth._session_file().stat().st_mode) == 0o600
    assert [item.name for item in cli_auth._session_file().parent.iterdir()] == ["session.json"]


def test_a_password_store_is_preferred_and_its_errors_reveal_nothing(monkeypatch):
    kept = {}

    def refuse(*_args):
        raise OSError("synthetic-secret")

    store = SimpleNamespace(get_password=lambda *key: kept.get(key), set_password=lambda s, a, v: kept.update({(s, a): v}),
                            delete_password=lambda *key: kept.pop(key))
    cli_auth._save_session(_session())
    monkeypatch.setattr(cli_auth, "_password_store", lambda: store)
    assert cli_auth._save_session(_session(access_token="new")) == "system password store"
    assert not cli_auth._session_file().exists()
    loaded = cli_auth.load_session()
    assert loaded and loaded.access_token == "new"
    cli_auth._delete_stored()
    assert not kept
    store.get_password = store.set_password = refuse
    for action in (cli_auth.load_session, lambda: cli_auth._save_session(_session()), cli_auth._delete_stored):
        with pytest.raises(RuntimeError) as error:
            action()
        assert "synthetic-secret" not in str(error.value)


def test_refusing_on_the_website_saves_nothing(monkeypatch, hosted, capsys):
    _browser(monkeypatch, hosted, approve=False)
    assert cli.main(["auth", "login"]) == 1
    assert "was not allowed" in capsys.readouterr().err
    assert cli_auth.load_session() is None


def test_an_answer_from_another_service_is_refused(monkeypatch, hosted):
    _browser(monkeypatch, hosted, change=lambda address: address.replace("iss=https%3A%2F%2Fapi.", "iss=https%3A%2F%2Fevil."))
    with pytest.raises(RuntimeError, match="did not come from DavDeploy"):
        cli_auth.login(api_url=API)
    assert cli_auth.load_session() is None


def test_the_listener_ignores_answers_to_another_sign_in():
    with cli_auth._Return("right-state") as listener:
        for query in ("code=x", "code=x&state=wrong", "code=x&state=right-state&state=right-state"):
            assert httpx.get(f"{listener.address}?{query}").status_code == 404
        assert httpx.get(f"{listener.address}x?code=x&state=right-state").status_code == 404
        assert not listener.arrived.is_set()
        assert httpx.get(f"{listener.address}?code=x&state=right-state").status_code == 200
        assert listener.query == {"code": "x", "state": "right-state"}


def test_signing_in_over_ssh_by_pasting_the_address(monkeypatch, hosted, capsys):
    monkeypatch.setattr(cli_auth.webbrowser, "open", lambda _page: pytest.fail("no browser here"))

    def paste():
        page = next(line for line in capsys.readouterr().err.splitlines() if line.startswith("https://"))
        return _decide(hosted, page)

    monkeypatch.setattr("builtins.input", paste)
    assert cli_auth.login(api_url=API, open_browser=False)["signed_in"] is True
    monkeypatch.setattr("builtins.input", lambda: "http://127.0.0.1:1/callback?code=x&state=other")
    with pytest.raises(RuntimeError, match="not from this sign-in"):
        cli_auth.login(api_url=API, open_browser=False)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))


def test_sign_in_rejects_insecure_or_credential_bearing_api_urls():
    for url in ("http://api.example.test", "https://user:pass@api.example.test", "https://api.example.test/?token=x"):
        with pytest.raises(RuntimeError, match="API URL"):
            cli_auth.login(api_url=url)


def test_sign_in_stops_when_the_api_names_another_service(hosted):
    with pytest.raises(RuntimeError, match="different sign-in service"):
        cli_auth.login(api_url="https://lookalike.example.test")


def test_an_old_session_is_refreshed_and_an_ended_one_says_so(monkeypatch, hosted):
    _browser(monkeypatch, hosted)
    cli_auth.login(api_url=API)
    first = cli_auth.load_session()
    assert first
    cli_auth._save_session(_session(access_token=first.access_token, refresh_token=first.refresh_token, expires_at=0))
    fresh = cli_auth.resolve_token(None, api_url=API + "/")
    saved = cli_auth.load_session()
    assert saved and fresh == saved.access_token != first.access_token
    assert saved.refresh_token != first.refresh_token
    cli_auth._save_session(_session(refresh_token="dvdr_unknown", expires_at=0))
    with pytest.raises(RuntimeError, match="davdeploy auth login"):
        cli_auth.resolve_token(None, api_url=API)


def test_a_busy_service_is_retried_and_does_not_end_the_session(monkeypatch):
    statuses = []

    def busy(_request):
        statuses.append(503)
        return httpx.Response(503)

    monkeypatch.setattr(cli_auth, "_http", lambda: httpx.Client(transport=httpx.MockTransport(busy)))
    monkeypatch.setattr(cli_auth.time, "sleep", lambda _seconds: None)
    cli_auth._save_session(_session(expires_at=0))
    with pytest.raises(RuntimeError, match="busy"):
        cli_auth.resolve_token(None, api_url=API)
    assert len(statuses) == 4 and cli_auth.load_session()


def test_signing_out_offline_says_the_access_still_exists(monkeypatch):
    def offline(_request):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(cli_auth, "_http", lambda: httpx.Client(transport=httpx.MockTransport(offline)))
    cli_auth._save_session(_session())
    assert "davdeploy.tech/agents" in cli_auth.logout()["note"]
    assert cli_auth.load_session() is None


def test_an_explicit_token_goes_straight_to_the_api_and_reads_no_session(monkeypatch):
    monkeypatch.setattr(cli_auth, "load_session", lambda: pytest.fail("the saved session should not be read"))
    assert cli_auth.resolve_token("explicit", api_url=API) == "explicit"
    assert cli_auth.request_url("explicit", API) == API
    assert cli_auth.request_url(None, API + "/") == API + "/cli"


def test_a_session_is_not_sent_to_a_different_api():
    cli_auth._save_session(_session())
    with pytest.raises(RuntimeError, match="different API URL"):
        cli_auth.resolve_token(None, api_url="https://untrusted.example.test")


def test_the_client_asks_a_token_provider_on_every_request():
    import httpx
    from davdeploy.client import ProductApiClient

    tokens, seen = iter(("first", "second")), []

    def handler(request):
        seen.append(request.headers["Authorization"])
        return httpx.Response(200, json={})

    client = ProductApiClient("https://api.example.test", lambda: next(tokens),
                              client=httpx.Client(transport=httpx.MockTransport(handler)))
    client.request("GET", "/api/v1/me")
    client.request("GET", "/api/v1/me")
    assert seen == ["Bearer first", "Bearer second"]


def test_the_client_retries_a_gateway_error_only_when_the_request_is_safe_to_repeat():
    import httpx
    from davdeploy.client import ProductApiClient

    statuses, seen = iter([503, 504, 200, 503, 503]), []

    def handler(request):
        seen.append(request.method)
        return httpx.Response(next(statuses), json={"ok": True})

    client = ProductApiClient("https://api.example.test", "token",
                              client=httpx.Client(transport=httpx.MockTransport(handler)))
    client.sleep = lambda _seconds: None
    assert client.request("GET", "/api/v1/me") == {"ok": True}
    assert seen == ["GET", "GET", "GET"]
    # A plain POST is not repeated: it may have taken effect.
    with pytest.raises(RuntimeError, match="503"):
        client.request("POST", "/api/v1/projects", {"name": "x"})
    assert seen[-1] == "POST" and seen.count("POST") == 1
