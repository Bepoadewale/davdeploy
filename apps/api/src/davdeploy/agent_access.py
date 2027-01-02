"""Routes that let AI apps and the CLI act for a signed-in person.

- ``/.well-known/...`` and ``/oauth/...``: how an app finds sign-in and trades its code for tokens.
- ``/api/v1/agent-access/...``: the website's approval page and its list of connected apps.
- ``/mcp``: the hosted MCP server. ``/cli/...``: the API, for the DavDeploy CLI.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import re
from typing import Any
from urllib.parse import parse_qsl, quote, urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from davdeploy import agent_grants as grants
from davdeploy.agent_clients import ClientError, register_client
from davdeploy.agent_dispatch import INTERNAL_ORIGIN, DelegatedTransport, dispatch
from davdeploy.client import ProductApiClient
from davdeploy.db import AuroraDatabaseUnavailable, SessionLocal, ensure_aurora_ready, session
from davdeploy.hosted_mcp_tools import HOSTED_TOOLS, INSTRUCTIONS, check_arguments, run_tool
from davdeploy.security import Principal, delegated_principal, verify_token

agent_router = APIRouter()
_LOG = logging.getLogger("davdeploy.agent_access")

METADATA_PATHS = (
    "/.well-known/oauth-protected-resource",
    "/.well-known/oauth-protected-resource/mcp",
    "/.well-known/oauth-authorization-server",
)
# Discovery, registration and an MCP app connecting must not wake a paused database.
# /mcp wakes it itself when a tool is called.
DATABASE_FREE_PATHS = frozenset({*METADATA_PATHS, "/oauth/register", "/mcp"})

MODERN_VERSION = "2026-07-28"
EARLIER_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
SERVER_INFO = {"name": "davdeploy", "title": "DavDeploy", "version": "1.0.0"}
MAX_MCP_BODY = 256 * 1024
MAX_FORM_BODY = 16 * 1024
MAX_RESULT_CHARACTERS = 100_000
_META = "io.modelcontextprotocol/"
_NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}

# What the CLI's commands use. Workspace members, credentials, billing, data deletion, support and
# connected apps stay on the website: a CLI token cannot reach them.
_CLI_PATHS = re.compile(
    r"/api/v1/(?:"
    r"me|workspace/plan-history|workspace/activity|audit-events|admin/customer-plan-revisions"
    r"|(?:projects|intents|deployment-plans|customer-plan-revisions|customer-plans|generated-plan-runs"
    r"|generated-plan-artifacts|generated-plan-apply-runs|cloud-connections|cloud-execution-runs|environments)"
    r"(?:/.*)?)"
)


def _website_user(request: Request, principal: Principal = Depends(verify_token)) -> Principal:
    """A person on the website. An app may never approve or manage apps, itself included."""
    if delegated_principal(request) is not None:
        raise HTTPException(403, "do this on the DavDeploy website")
    return principal


# --- Discovery and tokens -----------------------------------------------------------------------


@agent_router.get("/.well-known/oauth-protected-resource", include_in_schema=False)
@agent_router.get("/.well-known/oauth-protected-resource/mcp", include_in_schema=False)
def protected_resource_metadata() -> dict[str, Any]:
    return {
        "resource": grants.mcp_resource(),
        "resource_name": "DavDeploy",
        "authorization_servers": [grants.issuer()],
        "scopes_supported": list(grants.DEFAULT_MCP_SCOPES),
        "bearer_methods_supported": ["header"],
        "resource_documentation": f"{grants.frontend_origin()}/agents",
    }


@agent_router.get("/.well-known/oauth-authorization-server", include_in_schema=False)
def authorization_server_metadata() -> dict[str, Any]:
    issuer = grants.issuer()
    return {
        "issuer": issuer,
        "authorization_endpoint": f"{grants.frontend_origin()}/authorize",
        "token_endpoint": f"{issuer}/oauth/token",
        "registration_endpoint": f"{issuer}/oauth/register",
        "revocation_endpoint": f"{issuer}/oauth/revoke",
        "response_types_supported": ["code"],
        "response_modes_supported": ["query"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"],
        "revocation_endpoint_auth_methods_supported": ["none"],
        "scopes_supported": list(grants.MCP_SCOPES),
        "client_id_metadata_document_supported": True,
        "authorization_response_iss_parameter_supported": True,
    }


async def _bounded_body(request: Request, maximum: int) -> bytes:
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > maximum:
            raise HTTPException(413, "the request is too large")
    return body


def _oauth_error(code: str, description: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": code, "error_description": description}, status, headers=_NO_STORE)


@agent_router.post("/oauth/register", include_in_schema=False)
async def register(request: Request) -> Response:
    try:
        details = register_client(json.loads(await _bounded_body(request, MAX_FORM_BODY)))
    except ClientError as error:
        code = "invalid_redirect_uri" if "redirect" in str(error) else "invalid_client_metadata"
        return _oauth_error(code, str(error))
    except ValueError:
        return _oauth_error("invalid_client_metadata", "send the app's details as a JSON object")
    return JSONResponse(details, 201, headers=_NO_STORE)


async def _form(request: Request) -> dict[str, str] | None:
    try:
        pairs = parse_qsl((await _bounded_body(request, MAX_FORM_BODY)).decode(), max_num_fields=30)
    except ValueError:
        return None
    form = dict(pairs)
    return form if len(form) == len(pairs) else None  # a repeated field is ambiguous


def _exchange(form: dict[str, str]) -> dict[str, Any]:
    with SessionLocal() as db:
        if form.get("grant_type") == "authorization_code":
            return grants.exchange_code(db, form)
        if form.get("grant_type") == "refresh_token":
            return grants.refresh_tokens(db, form)
    raise grants.OAuthError("unsupported_grant_type", "use authorization_code or refresh_token")


@agent_router.post("/oauth/token", include_in_schema=False)
async def token(request: Request) -> Response:
    form = await _form(request)
    if form is None:
        return _oauth_error("invalid_request", "send each form field once")
    try:
        return JSONResponse(await run_in_threadpool(_exchange, form), headers=_NO_STORE)
    except grants.OAuthError as error:
        return _oauth_error(error.code, error.description)


@agent_router.post("/oauth/revoke", include_in_schema=False)
async def revoke(request: Request) -> Response:
    form = await _form(request)
    if form is None:
        return _oauth_error("invalid_request", "send each form field once")

    def run() -> None:
        with SessionLocal() as db:
            grants.revoke_token(db, form.get("token"))

    await run_in_threadpool(run)
    return Response(status_code=200, headers=_NO_STORE)


# --- The website's approval page and connected apps ---------------------------------------------


class AuthorizationParameters(BaseModel):
    client_id: str = Field(max_length=2048)
    redirect_uri: str = Field(max_length=1000)
    response_type: str = Field(max_length=40)
    code_challenge: str = Field(max_length=200)
    code_challenge_method: str = Field(max_length=10)
    state: str | None = Field(default=None, max_length=2048)
    scope: str | None = Field(default=None, max_length=1000)
    resource: str | None = Field(default=None, max_length=500)


class AuthorizationDecision(BaseModel):
    request: AuthorizationParameters
    approve: bool
    scopes: list[str] = Field(default_factory=list, max_length=10)


class PermissionChange(BaseModel):
    scopes: list[str] = Field(max_length=10)


def _read_request(parameters: AuthorizationParameters) -> grants.AuthorizationRequest:
    try:
        return grants.read_authorization_request(parameters.model_dump())
    except ClientError as error:
        raise HTTPException(422, str(error)) from error


@agent_router.post("/api/v1/agent-access/requests")
def describe_authorization(
    parameters: AuthorizationParameters, _: Principal = Depends(_website_user)
) -> dict[str, Any]:
    """Who is asking and for what, for the approval page. Nothing is recorded."""
    return grants.describe_request(_read_request(parameters))


@agent_router.post("/api/v1/agent-access/decisions")
def decide_authorization(
    decision: AuthorizationDecision,
    principal: Principal = Depends(_website_user),
    db: Session = Depends(session),
) -> dict[str, str]:
    request = _read_request(decision.request)
    return {"redirect_to": grants.decide(db, principal, request, decision.approve, decision.scopes)}


@agent_router.get("/api/v1/agent-access/connections")
def connected_apps(
    principal: Principal = Depends(_website_user), db: Session = Depends(session)
) -> list[dict[str, Any]]:
    return grants.list_grants(db, principal)


@agent_router.put("/api/v1/agent-access/connections/{grant_id}", status_code=204)
def change_app_permissions(
    grant_id: str,
    change: PermissionChange,
    principal: Principal = Depends(_website_user),
    db: Session = Depends(session),
) -> Response:
    try:
        grants.change_scopes(db, principal, grant_id, change.scopes)
    except KeyError as error:
        raise HTTPException(404, "connected app not found") from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return Response(status_code=204)


@agent_router.delete("/api/v1/agent-access/connections/{grant_id}", status_code=204)
def disconnect_app(
    grant_id: str, principal: Principal = Depends(_website_user), db: Session = Depends(session)
) -> Response:
    try:
        grants.disconnect(db, principal, grant_id)
    except KeyError as error:
        raise HTTPException(404, "connected app not found") from error
    return Response(status_code=204)


# --- Checking an app's token --------------------------------------------------------------------


def _bearer(request: Request) -> str:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    return value.strip() if scheme.lower() == "bearer" else ""


def _caller(token_value: str, resource: str) -> grants.AgentCaller | None:
    with SessionLocal() as db:
        return grants.authenticate(db, token_value, resource)


def _challenge(status: int, scopes: tuple[str, ...], error: str | None = None) -> JSONResponse:
    parts = [
        *([f'error="{error}"'] if error else []),
        f'resource_metadata="{grants.issuer()}/.well-known/oauth-protected-resource/mcp"',
        f'scope="{" ".join(scopes)}"',
    ]
    detail = "this connection does not allow that" if status == 403 else "sign in to DavDeploy"
    return JSONResponse(
        {"error": error or "unauthorized", "error_description": detail},
        status,
        headers={"WWW-Authenticate": "Bearer " + ", ".join(parts), **_NO_STORE},
    )


# --- The CLI ------------------------------------------------------------------------------------


@agent_router.api_route(
    "/cli/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False
)
async def cli_request(path: str, request: Request) -> Response:
    token_value = _bearer(request)
    if not grants.looks_current(token_value):
        return JSONResponse({"detail": "sign in again: davdeploy auth login"}, 401)
    caller = await run_in_threadpool(_caller, token_value, grants.cli_resource())
    if caller is None or grants.CLI not in caller.scopes:
        return JSONResponse({"detail": "sign in again: davdeploy auth login"}, 401)
    if not caller.within_limit:
        return JSONResponse({"detail": "too many requests; wait a minute"}, 429, headers={"Retry-After": "60"})
    target = f"/{path}"
    if not _CLI_PATHS.fullmatch(target) or any(part in {".", ".."} for part in target.split("/")):
        return JSONResponse({"detail": "the CLI cannot do this; use the DavDeploy website"}, 403)
    body = await _bounded_body(request, 1024 * 1024)
    query = f"?{request.url.query}" if request.url.query else ""
    result = await dispatch(
        request.app, caller.principal, request.method, quote(target, safe="/") + query, request.headers, body
    )
    headers = {name: result.headers[name] for name in ("content-type", "retry-after") if name in result.headers}
    return Response(result.content, result.status_code, headers)


# --- The hosted MCP server ----------------------------------------------------------------------


class _RpcError(Exception):
    def __init__(self, code: int, message: str, status: int = 400, data: Any = None):
        super().__init__(message)
        self.code, self.message, self.status, self.data = code, message, status, data


def _rpc_error(request_id: Any, error: _RpcError) -> JSONResponse:
    body: dict[str, Any] = {"code": error.code, "message": error.message}
    if error.data is not None:
        body["data"] = error.data
    return JSONResponse({"jsonrpc": "2.0", "id": request_id, "error": body}, error.status)


def _origin_allowed(origin: str | None) -> bool:
    """Refuse a page served over plain HTTP or from nowhere. Apps outside a browser send no Origin."""
    if origin is None or origin == grants.frontend_origin():
        return True
    parsed = urlsplit(origin)
    return parsed.scheme not in {"", "http", "file"} and bool(parsed.netloc)


def _header_value(value: str | None) -> str | None:
    if value and value.startswith("=?base64?") and value.endswith("?="):
        try:
            return base64.b64decode(value[9:-2], validate=True).decode()
        except (binascii.Error, ValueError):
            return None
    return value


def _modern(request: Request, message: dict[str, Any], params: dict[str, Any]) -> bool:
    """Whether this request uses the 2026-07-28 protocol; raises when its parts disagree."""
    meta = params.get("_meta")
    meta = meta if isinstance(meta, dict) else {}
    version = meta.get(f"{_META}protocolVersion")
    header = request.headers.get("mcp-protocol-version")
    if version is None and (header is None or header in EARLIER_VERSIONS):
        return False
    if version != header:
        raise _RpcError(-32020, "MCP-Protocol-Version does not match the request body")
    if version != MODERN_VERSION:
        raise _RpcError(-32022, "unsupported protocol version", data={
            "supported": [MODERN_VERSION, *EARLIER_VERSIONS], "requested": str(version)[:40]})
    if _header_value(request.headers.get("mcp-method")) != message["method"]:
        raise _RpcError(-32020, "Mcp-Method does not match the request body")
    if message["method"] == "tools/call" and _header_value(request.headers.get("mcp-name")) != params.get("name"):
        raise _RpcError(-32020, "Mcp-Name does not match the request body")
    if not isinstance(meta.get(f"{_META}clientCapabilities"), dict):
        raise _RpcError(-32602, "clientCapabilities is required in _meta")
    return True


def _describe_server(method: str, params: dict[str, Any], modern: bool) -> dict[str, Any] | None:
    """Answers that hold for everyone, given without touching the database."""
    if method == "tools/list":
        result: dict[str, Any] = {"tools": [tool for _, tool, _ in HOSTED_TOOLS.values()]}
        return {**result, "ttlMs": 300_000, "cacheScope": "public"} if modern else result
    if modern:
        if method == "server/discover":
            return {
                "supportedVersions": [MODERN_VERSION, *EARLIER_VERSIONS], "capabilities": {"tools": {}},
                "instructions": INSTRUCTIONS, "ttlMs": 300_000, "cacheScope": "public",
            }
        return None
    if method == "initialize":
        asked = params.get("protocolVersion")
        return {
            "protocolVersion": asked if asked in EARLIER_VERSIONS else EARLIER_VERSIONS[0],
            "capabilities": {"tools": {}}, "serverInfo": SERVER_INFO, "instructions": INSTRUCTIONS,
        }
    return {} if method == "ping" else None


def _tool_result(payload: Any, error: bool = False) -> dict[str, Any]:
    text = payload if isinstance(payload, str) else json.dumps(payload, default=str)
    if len(text) > MAX_RESULT_CHARACTERS:
        text = text[:MAX_RESULT_CHARACTERS] + "\n[Cut short: the full answer is on the DavDeploy website.]"
    result: dict[str, Any] = {"content": [{"type": "text", "text": text}]}
    return {**result, "isError": True} if error else result


def _call_tool(
    application: Any, token_value: str, name: str, arguments: dict[str, Any]
) -> dict[str, Any] | JSONResponse:
    try:
        ensure_aurora_ready()
    except AuroraDatabaseUnavailable:
        return _tool_result("DavDeploy is waking up. Call this tool again in 15 seconds.", error=True)
    caller = _caller(token_value, grants.mcp_resource())
    if caller is None:
        return _challenge(401, grants.DEFAULT_MCP_SCOPES, "invalid_token")
    scope = HOSTED_TOOLS[name][0]
    if scope not in caller.scopes:
        return _challenge(403, (scope,), "insufficient_scope")
    if not caller.within_limit:
        return _tool_result("Too many calls. Wait a minute, then check less often.", error=True)
    problem = check_arguments(name, arguments)
    if problem:
        return _tool_result(problem, error=True)
    _LOG.info("mcp_tool grant=%s tool=%s", caller.grant_id, name)
    with httpx.Client(transport=DelegatedTransport(application, caller.principal)) as http:
        # No retries here: the whole call must end within API Gateway's 29 seconds.
        client = ProductApiClient(INTERNAL_ORIGIN, "", http, retry_delays=())
        try:
            return _tool_result(run_tool(name, client, arguments))
        except (RuntimeError, ValueError, KeyError, TypeError) as error:
            return _tool_result(str(error), error=True)


def _parse(raw: bytes) -> dict[str, Any]:
    try:
        message = json.loads(raw)
    except ValueError as error:
        raise _RpcError(-32700, "the request is not valid JSON") from error
    if (
        not isinstance(message, dict)
        or message.get("jsonrpc") != "2.0"
        or not isinstance(message.get("method"), str)
        or not isinstance(message.get("params", {}), dict)
    ):
        raise _RpcError(-32600, "send one JSON-RPC request")
    return message


async def _answer(request: Request, message: dict[str, Any], token_value: str) -> dict[str, Any] | Response:
    method, params = message["method"], message.get("params", {})
    modern = _modern(request, message, params)
    result: dict[str, Any] | JSONResponse | None = _describe_server(method, params, modern)
    if result is None and method == "tools/call":
        name, arguments = params.get("name"), params.get("arguments") or {}
        if not isinstance(name, str) or name not in HOSTED_TOOLS or not isinstance(arguments, dict):
            raise _RpcError(-32602, "unknown tool or invalid arguments", 400 if modern else 200)
        result = await run_in_threadpool(_call_tool, request.app, token_value, name, arguments)
    if result is None:
        raise _RpcError(-32601, "method not found", 404 if modern else 200)
    if isinstance(result, Response) or not modern:
        return result
    return {**result, "resultType": "complete", "_meta": {f"{_META}serverInfo": SERVER_INFO}}


@agent_router.post("/mcp", include_in_schema=False)
async def mcp_request(request: Request) -> Response:
    if not _origin_allowed(request.headers.get("origin")):
        return JSONResponse({"detail": "this page may not call the MCP server"}, 403)
    token_value = _bearer(request)
    if not grants.looks_current(token_value):
        return _challenge(401, grants.DEFAULT_MCP_SCOPES, "invalid_token" if token_value else None)
    request_id = None
    try:
        message = _parse(await _bounded_body(request, MAX_MCP_BODY))
        request_id = message.get("id")
        if request_id is None:
            return Response(status_code=202)
        if isinstance(request_id, bool) or not isinstance(request_id, (str, int)):
            request_id = None
            raise _RpcError(-32600, "the request id must be text or a whole number")
        answer = await _answer(request, message, token_value)
    except _RpcError as error:
        return _rpc_error(request_id, error)
    if isinstance(answer, Response):
        return answer
    return JSONResponse({"jsonrpc": "2.0", "id": request_id, "result": answer}, headers=_NO_STORE)


@agent_router.api_route("/mcp", methods=["GET", "DELETE"], include_in_schema=False)
def mcp_unsupported_method() -> Response:
    return Response(status_code=405, headers={"Allow": "POST"})
