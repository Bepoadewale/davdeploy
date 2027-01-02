"""Sign the CLI in through the browser, and keep the session in the system's password store.

The person signs in and approves on the DavDeploy website. The CLI never sees a password: it gets
its own access, which the person can end under Agents and CLI (docs/CLI_AUTHENTICATION.md).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sys
import tempfile
import threading
import time
import webbrowser
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Self
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from davdeploy.client import ProductApiClient
from davdeploy.progress import terminal_progress

DEFAULT_API_URL = "https://api.davdeploy.tech"
CLIENT_ID = "davdeploy-cli"
STORE_SERVICE = "davdeploy-cli-session-v2"
STORE_ACCOUNT = "active"
CALLBACK_PATH = "/callback"
SIGN_IN_SECONDS = 600
REFRESH_RETRY_SECONDS = (2, 5, 10)
SIGN_IN_AGAIN = "Your DavDeploy sign-in has ended; run `davdeploy auth login`."

_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>DavDeploy</title>
<body style="font-family:system-ui,sans-serif;max-width:32rem;margin:20vh auto;padding:0 1rem">
<h1>{title}</h1><p>{text}</p></body></html>"""


@dataclass
class CliSession:
    api_url: str
    access_token: str
    refresh_token: str
    expires_at: int


# --- Where the session is kept ------------------------------------------------------------------


def _session_file() -> Path:
    base = os.getenv("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "davdeploy" / "session.json"


def _password_store() -> Any | None:
    """The system's password store, or None where there is none (a server, a container)."""
    try:
        # Imported here: the API server loads this module and has no password store.
        import keyring
        from keyring.backends.fail import Keyring as NoStore

        return None if isinstance(keyring.get_keyring(), NoStore) else keyring
    except ImportError:
        return None


def _read_stored() -> str | None:
    store = _password_store()
    if store is not None:
        try:
            value = store.get_password(STORE_SERVICE, STORE_ACCOUNT)
        except Exception as error:
            # Never repeat the store's own message: it can hold what was being read.
            raise RuntimeError("Your system's password store refused to give the DavDeploy sign-in.") from error
        if value:
            return value
    try:
        return _session_file().read_text()
    except FileNotFoundError:
        return None


def _write_stored(value: str) -> str:
    """Keep the session and say where."""
    store = _password_store()
    if store is not None:
        try:
            store.set_password(STORE_SERVICE, STORE_ACCOUNT, value)
        except Exception as error:
            raise RuntimeError("Your system's password store refused to keep the DavDeploy sign-in.") from error
        _session_file().unlink(missing_ok=True)
        return "system password store"
    path = _session_file()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # mkstemp creates the file readable by this user only; replacing is all or nothing.
    handle, temporary = tempfile.mkstemp(dir=path.parent)
    with os.fdopen(handle, "w") as file:
        file.write(value)
    os.replace(temporary, path)
    return f"{path} (only you can read it; this computer has no password store)"


def _delete_stored() -> None:
    store = _password_store()
    if store is not None:
        try:
            if store.get_password(STORE_SERVICE, STORE_ACCOUNT):
                store.delete_password(STORE_SERVICE, STORE_ACCOUNT)
        except Exception as error:
            raise RuntimeError("Your system's password store refused to remove the DavDeploy sign-in.") from error
    _session_file().unlink(missing_ok=True)


def load_session() -> CliSession | None:
    value = _read_stored()
    if not value:
        return None
    try:
        return CliSession(**json.loads(value))
    except (ValueError, TypeError) as error:
        raise RuntimeError("The saved DavDeploy sign-in is unreadable; run `davdeploy auth login`.") from error


def _save_session(session: CliSession) -> str:
    return _write_stored(json.dumps(asdict(session), separators=(",", ":")))


# --- Talking to the sign-in service -------------------------------------------------------------


def _http() -> httpx.Client:
    return httpx.Client(timeout=35)


def _validate_api_url(api_url: str) -> str:
    parsed = urlsplit(api_url)
    loopback = (parsed.hostname or "").lower() in {"localhost", "127.0.0.1", "::1"}
    if not parsed.netloc or (parsed.scheme != "https" and not (parsed.scheme == "http" and loopback)):
        raise RuntimeError("Use an HTTPS DavDeploy API URL for sign-in; HTTP is allowed only for localhost.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise RuntimeError("The sign-in API URL must not contain credentials, a query, or a fragment.")
    return api_url.rstrip("/")


def _authorization_page(api_url: str) -> str:
    try:
        with _http() as http:
            reply = http.get(f"{api_url}/.well-known/oauth-authorization-server")
            reply.raise_for_status()
            details = reply.json()
            issuer, page = details["issuer"], details["authorization_endpoint"]
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        raise RuntimeError(f"Could not reach DavDeploy sign-in at {api_url}.") from error
    if issuer != api_url:
        raise RuntimeError("This API URL names a different sign-in service; nothing was sent to it.")
    _validate_api_url(page)
    return page


def _tokens(api_url: str, form: dict[str, str], retry_delays: tuple[int, ...] = ()) -> CliSession:
    try:
        with _http() as http:
            for delay in (*retry_delays, None):
                reply = http.post(f"{api_url}/oauth/token", data={"client_id": CLIENT_ID, **form})
                if delay is None or reply.status_code not in {502, 503, 504}:
                    break
                time.sleep(delay)
    except httpx.HTTPError as error:
        raise RuntimeError("Could not reach DavDeploy; check your connection and try again.") from error
    if reply.status_code >= 500 or reply.status_code == 429:
        raise RuntimeError("DavDeploy is busy; try again in a minute.")
    try:
        body = reply.json()
        if reply.status_code == 200:
            return CliSession(api_url, body["access_token"], body["refresh_token"],
                              int(time.time()) + int(body["expires_in"]))
    except (ValueError, KeyError, TypeError):
        pass
    raise RuntimeError(SIGN_IN_AGAIN)


def _refresh_session(session: CliSession) -> CliSession:
    # Repeating a refresh is safe: DavDeploy accepts the same one again for a minute.
    fresh = _tokens(session.api_url, {"grant_type": "refresh_token", "refresh_token": session.refresh_token},
                    REFRESH_RETRY_SECONDS)
    _save_session(fresh)
    return fresh


def resolve_token(explicit_token: str | None, *, api_url: str) -> str | None:
    if explicit_token:
        return explicit_token
    session = load_session()
    if not session:
        return None
    if session.api_url != api_url.rstrip("/"):
        raise RuntimeError(
            "The saved DavDeploy sign-in belongs to a different API URL; sign in for this API before continuing."
        )
    if session.expires_at <= int(time.time()) + 60:
        session = _refresh_session(session)
    return session.access_token


def request_url(explicit_token: str | None, api_url: str) -> str:
    """A signed-in CLI calls the API through /cli, which accepts only the CLI's own access."""
    return api_url.rstrip("/") + ("" if explicit_token else "/cli")


# --- Signing in ---------------------------------------------------------------------------------


class _Return:
    """Listens on this computer, for this sign-in only, for the browser to come back."""

    def __init__(self, state: str):
        self.query: dict[str, str] | None = None
        self.arrived = threading.Event()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 10  # A browser may open a connection and never use it.

            def do_GET(self) -> None:
                parsed = urlsplit(self.path)
                query = _single_values(parsed.query)
                if parsed.path != CALLBACK_PATH or not hmac.compare_digest(
                    query.get("state", "").encode(), state.encode()
                ):
                    self.send_error(404)
                    return
                allowed = "code" in query
                page = _PAGE.format(
                    title="Return to your terminal." if allowed else "Not allowed.",
                    text="You can close this tab.",
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                self.wfile.write(page)
                outer.query = query
                outer.arrived.set()

            def log_message(self, format: str, *args: Any) -> None:
                """The request line holds the sign-in code, so nothing is logged."""

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            # On Windows, reuse would let another program take this port.
            allow_reuse_address = os.name != "nt"

        self.server = Server(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.server.server_address[1]}{CALLBACK_PATH}"

    def __enter__(self) -> Self:
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_error: object) -> None:
        self.server.shutdown()
        self.server.server_close()


def _single_values(query: str) -> dict[str, str]:
    return {name: values[0] for name, values in parse_qs(query).items() if len(values) == 1}


def _say(text: str) -> None:
    # stderr, so the JSON result on stdout stays clean.
    print(text, file=sys.stderr, flush=True)


def _wait_for_return(page: str, state: str, listener: _Return, open_browser: bool) -> dict[str, str]:
    if open_browser:
        _say(f"Opening your browser to sign in. If it does not open, visit:\n\n{page}\n")
        webbrowser.open(page)
        _say("Waiting for you to approve in the browser. Press Ctrl+C to stop.")
        # Short waits, so Ctrl+C works on Windows too.
        deadline = time.monotonic() + SIGN_IN_SECONDS
        while not listener.arrived.wait(0.5):
            if time.monotonic() > deadline:
                raise RuntimeError("Nobody approved the sign-in in time; run `davdeploy auth login` again.")
        return listener.query or {}
    _say(f"Open this address in any browser and approve:\n\n{page}\n")
    _say("The browser then goes to an address that starts with http://127.0.0.1 and may not load.")
    _say("Copy that whole address and paste it here:")
    try:
        query = _single_values(urlsplit(input().strip()).query)
    except EOFError as error:
        raise RuntimeError("No address was pasted; nothing was saved.") from error
    if not hmac.compare_digest(query.get("state", "").encode(), state.encode()):
        raise RuntimeError("That address is not from this sign-in; nothing was saved.")
    return query


def login(*, api_url: str, open_browser: bool = True) -> dict[str, Any]:
    api_url = _validate_api_url(api_url)
    page = _authorization_page(api_url)
    verifier, state = secrets.token_urlsafe(64), secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    with _Return(state) as listener:
        query = _wait_for_return(f"{page}?" + urlencode({
            "response_type": "code",
            "client_id": CLIENT_ID,
            "redirect_uri": listener.address,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": state,
            "resource": f"{api_url}/cli",
        }), state, listener, open_browser)
    if query.get("iss") != api_url:
        raise RuntimeError("The answer did not come from DavDeploy; nothing was saved.")
    if "code" not in query:
        raise RuntimeError("The sign-in was not allowed; nothing was saved.")
    with terminal_progress("Opening your workspace"):
        session = _tokens(api_url, {
            "grant_type": "authorization_code",
            "code": query["code"],
            "redirect_uri": listener.address,
            "code_verifier": verifier,
        })
        kept = _save_session(session)
        person = ProductApiClient(request_url(None, api_url), session.access_token).request("GET", "/api/v1/me")
    return {"signed_in": True, "workspace": _workspace(person), "kept_in": kept}


def _workspace(person: Any) -> str | None:
    return ((person or {}).get("workspace") or {}).get("name") if isinstance(person, dict) else None


def status(*, api_url: str) -> dict[str, Any]:
    token = resolve_token(None, api_url=api_url)
    if not token:
        return {"signed_in": False}
    with terminal_progress("Checking your sign-in"):
        person = ProductApiClient(request_url(None, api_url), token).request("GET", "/api/v1/me")
    return {"signed_in": True, "workspace": _workspace(person), "api_url": api_url.rstrip("/")}


def logout() -> dict[str, Any]:
    """Forget the session here, and end its access at DavDeploy."""
    try:
        session = load_session()
    except RuntimeError:
        session = None
    ended = session is None
    if session:
        try:
            with _http() as http:
                ended = http.post(f"{session.api_url}/oauth/revoke", data={
                    "client_id": CLIENT_ID, "token": session.refresh_token}).is_success
        except httpx.HTTPError:
            ended = False
    _delete_stored()
    if ended:
        return {"signed_in": False}
    return {"signed_in": False, "note": "DavDeploy could not be reached. Disconnect the CLI at "
                                        "https://davdeploy.tech/agents to end its access there too."}
