"""Which apps may ask to act for a person, and where their sign-in may return.

An app identifies itself in one of three ways:

- the DavDeploy CLI, which is built in;
- a Client ID Metadata Document: its client ID is an HTTPS address that serves its details;
- registration (RFC 7591) for apps without one. Anyone may register, so a registration proves
  nothing and is not stored: the client ID carries the details, and the approval page says the
  name is unverified.
"""

from __future__ import annotations

import base64
import ipaddress
import json
import re
import socket
import threading
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

CLI_CLIENT_ID = "davdeploy-cli"
REGISTERED_PREFIX = "reg_"
MAX_CLIENT_ID = 2048
MAX_DOCUMENT_BYTES = 16 * 1024
MAX_REDIRECT_URIS = 10
DOCUMENT_TIMEOUT_SECONDS = 4.0
DOCUMENT_CACHE_SECONDS = 300.0
LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
# Desktop editors that receive their sign-in through their own address scheme.
APP_SCHEMES = frozenset({"cursor", "vscode", "vscode-insiders", "windsurf"})
_CONTROL = re.compile(r"[\x00-\x20\x7f-\x9f\\]")
_INVISIBLE = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]")


class ClientError(ValueError):
    """The app is unknown, or asks for something its own details do not allow."""


@dataclass(frozen=True)
class AgentClient:
    client_id: str
    name: str
    host: str  # where its identity comes from; "" when nothing vouches for its name
    redirect_uris: tuple[str, ...]
    loopback_any_port: bool = True

    @property
    def first_party(self) -> bool:
        return self.client_id == CLI_CLIENT_ID


CLI_CLIENT = AgentClient(
    CLI_CLIENT_ID, "DavDeploy CLI", "davdeploy.tech", ("http://127.0.0.1/callback",)
)


def _clean_name(value: Any, fallback: str) -> str:
    name = _INVISIBLE.sub("", value).strip() if isinstance(value, str) else ""
    return (name or fallback)[:100]


def valid_redirect_uri(uri: Any) -> bool:
    """HTTPS, this computer, or a known editor's own scheme; never javascript:, data: and the like."""
    if not isinstance(uri, str) or not uri or len(uri) > 1000 or _CONTROL.search(uri):
        return False
    try:
        parsed = urlsplit(uri)
        host = parsed.hostname
        _ = parsed.port
    except ValueError:
        return False
    if parsed.fragment or "#" in uri or parsed.username is not None or parsed.password is not None:
        return False
    if parsed.scheme == "https":
        return bool(host)
    if parsed.scheme == "http":
        return host in LOOPBACK_HOSTS
    return parsed.scheme in APP_SCHEMES and bool(host)


def is_loopback(uri: str) -> bool:
    parsed = urlsplit(uri)
    return parsed.scheme == "http" and parsed.hostname in LOOPBACK_HOSTS


def redirect_allowed(client: AgentClient, uri: str) -> bool:
    """An exact match, except that an app on this computer picks its port each time (RFC 8252)."""
    if not valid_redirect_uri(uri):
        return False
    if uri in client.redirect_uris:
        return True
    if not is_loopback(uri):
        return False
    asked = urlsplit(uri)
    return any(
        is_loopback(known)
        and (urlsplit(known).hostname, urlsplit(known).path, urlsplit(known).query)
        == (asked.hostname, asked.path, asked.query)
        for known in client.redirect_uris
    )


def _redirect_uris(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_REDIRECT_URIS:
        raise ClientError("the app must list between 1 and 10 redirect_uris")
    if not all(valid_redirect_uri(uri) for uri in value):
        raise ClientError("the app lists a redirect address that is not allowed")
    return tuple(value)


def register_client(body: Any) -> dict[str, Any]:
    """Dynamic registration. Nothing is stored; the same details always give the same client ID."""
    if not isinstance(body, dict):
        raise ClientError("send the app's details as a JSON object")
    uris = _redirect_uris(body.get("redirect_uris"))
    name = _clean_name(body.get("client_name"), "An unnamed app")
    packed = json.dumps({"n": name, "r": uris}, separators=(",", ":"), sort_keys=True).encode()
    client_id = REGISTERED_PREFIX + base64.urlsafe_b64encode(packed).decode().rstrip("=")
    if len(client_id) > MAX_CLIENT_ID:
        raise ClientError("the app's details are too long")
    return {
        "client_id": client_id,
        "client_name": name,
        "redirect_uris": list(uris),
        "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
    }


def _registered_client(client_id: str) -> AgentClient:
    encoded = client_id.removeprefix(REGISTERED_PREFIX)
    try:
        details = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        uris = _redirect_uris(details["r"])
        name = _clean_name(details["n"], "An unnamed app")
    except (ValueError, KeyError, TypeError) as error:
        raise ClientError("this app's client ID is not valid") from error
    return AgentClient(client_id, name, "", uris)


def _document_url(client_id: str) -> str:
    parsed = urlsplit(client_id)
    host = (parsed.hostname or "").lower()
    plain = (
        parsed.scheme == "https"
        and "." in host
        and parsed.path not in {"", "/"}
        and not any(part in {".", ".."} for part in parsed.path.split("/"))
    )
    if (
        not plain
        or parsed.port not in {None, 443}
        or parsed.username is not None
        or parsed.password is not None
        or "#" in client_id
        or _CONTROL.search(client_id)
    ):
        raise ClientError("this app's client ID is not a valid address")
    return host


def _require_public_host(host: str) -> None:
    """Refuse an address inside a private network, so an app cannot point this server at one."""
    try:
        found = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as error:
        raise ClientError("this app's details could not be read") from error
    if not found or not all(ipaddress.ip_address(item[4][0]).is_global for item in found):
        raise ClientError("this app's client ID is not a public address")


def _fetch_document(url: str) -> Any:
    host = _document_url(url)
    _require_public_host(host)
    body = b""
    try:
        with httpx.stream(
            "GET",
            url,
            timeout=DOCUMENT_TIMEOUT_SECONDS,
            follow_redirects=False,
            trust_env=False,
            headers={"Accept": "application/json", "User-Agent": "DavDeploy"},
        ) as response:
            if response.status_code != 200:
                raise ClientError("this app's details could not be read")
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) > MAX_DOCUMENT_BYTES:
                    raise ClientError("this app's details are too long")
        return json.loads(body)
    except (httpx.HTTPError, ValueError) as error:
        if isinstance(error, ClientError):
            raise
        raise ClientError("this app's details could not be read") from error


_documents: dict[str, tuple[float, AgentClient]] = {}
_documents_lock = threading.Lock()


def _document_client(client_id: str) -> AgentClient:
    host = _document_url(client_id)
    now = time.monotonic()
    with _documents_lock:
        cached = _documents.get(client_id)
    if cached and cached[0] > now:
        return cached[1]
    document = _fetch_document(client_id)
    if not isinstance(document, dict) or document.get("client_id") != client_id:
        raise ClientError("this app's details do not match its client ID")
    client = AgentClient(
        client_id, _clean_name(document.get("client_name"), host), host,
        _redirect_uris(document.get("redirect_uris")),
    )
    with _documents_lock:
        if len(_documents) >= 100:
            _documents.clear()
        _documents[client_id] = (now + DOCUMENT_CACHE_SECONDS, client)
    return client


def resolve_client(client_id: Any) -> AgentClient:
    if not isinstance(client_id, str) or not client_id or len(client_id) > MAX_CLIENT_ID:
        raise ClientError("this app's client ID is not valid")
    if client_id == CLI_CLIENT_ID:
        return CLI_CLIENT
    if client_id.startswith(REGISTERED_PREFIX):
        return _registered_client(client_id)
    if client_id.startswith("https://"):
        return _document_client(client_id)
    raise ClientError("DavDeploy does not know this app")
