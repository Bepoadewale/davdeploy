"""Grants and tokens: letting an AI app or the CLI act for a person, and taking that back.

The person approves on the DavDeploy website, signed in as usual. The app receives a code that
works once, trades it for an access token (one hour) and a refresh token that changes on every
use. Only digests are stored. Every call reads the person's current membership and role, so
removing a member or revoking a grant takes effect at once.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode, urlsplit, urlunsplit

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from davdeploy.agent_clients import (
    AgentClient,
    ClientError,
    is_loopback,
    redirect_allowed,
    resolve_client,
)
from davdeploy.audit_log import record_audit
from davdeploy.models import AgentGrant, AgentToken, ProductUser
from davdeploy.security import Principal

CODE_LIFETIME = timedelta(minutes=5)
ACCESS_LIFETIME = timedelta(hours=1)
REFRESH_LIFETIME = timedelta(days=30)
GRANT_LIFETIME = timedelta(days=90)
# An app that lost the reply to a refresh may send the same token again this soon after.
REFRESH_RETRY = timedelta(seconds=60)
CALLS_PER_MINUTE = 60
ACCESS_PREFIX = "dvda_"
REFRESH_PREFIX = "dvdr_"
CODE_PREFIX = "dvdc_"

READ = "davdeploy:read"
PLAN = "davdeploy:plan"
DEPLOY = "davdeploy:deploy"
CLI = "davdeploy:cli"
MCP_SCOPES = (READ, PLAN, DEPLOY)
# What an AI app is asked to request first. Deploying is always a separate choice.
DEFAULT_MCP_SCOPES = (READ, PLAN)
SCOPE_TEXT = {
    READ: "See your projects, plans, costs, logs and deployment status",
    PLAN: "Create projects and plans, and change a project's plain settings",
    DEPLOY: "Deploy or tear down a plan that a person has already approved",
    CLI: "Use DavDeploy from the command line as you, including approving plans",
}
_CHALLENGE = re.compile(r"[A-Za-z0-9_-]{43}")
_VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}")


class OAuthError(Exception):
    def __init__(self, code: str, description: str):
        super().__init__(description)
        self.code = code
        self.description = description


def frontend_origin() -> str:
    return os.getenv("DAVDEPLOY_FRONTEND_ORIGIN", "").rstrip("/") or "http://localhost:5173"


def issuer() -> str:
    """This API's public address. Never taken from a request header."""
    configured = os.getenv("DAVDEPLOY_PUBLIC_API_URL", "").rstrip("/")
    if configured:
        return configured
    parsed = urlsplit(frontend_origin())
    if parsed.scheme == "https":
        return f"https://api.{parsed.netloc}"
    return "http://127.0.0.1:8080"


def mcp_resource() -> str:
    return f"{issuer()}/mcp"


def cli_resource() -> str:
    return f"{issuer()}/cli"


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class AuthorizationRequest:
    client: AgentClient
    redirect_uri: str
    state: str | None
    code_challenge: str
    resource: str
    scopes: tuple[str, ...]


def read_authorization_request(params: dict[str, Any]) -> AuthorizationRequest:
    """Check what an app asks for. An error here is shown to the person, never redirected."""
    client = resolve_client(params.get("client_id"))
    redirect_uri = params.get("redirect_uri")
    if not isinstance(redirect_uri, str) or not redirect_allowed(client, redirect_uri):
        raise ClientError("this app asked to return to an address it has not listed")
    if params.get("response_type") != "code":
        raise ClientError("this app asked for an unsupported kind of sign-in")
    challenge = params.get("code_challenge")
    if (
        params.get("code_challenge_method") != "S256"
        or not isinstance(challenge, str)
        or not _CHALLENGE.fullmatch(challenge)
    ):
        raise ClientError("this app did not protect its sign-in (PKCE S256 is required)")
    state = params.get("state")
    if state is not None and (not isinstance(state, str) or len(state) > 2048):
        raise ClientError("this app sent an invalid state")
    expected = cli_resource() if client.first_party else mcp_resource()
    resource = params.get("resource") or expected
    # Only the CLI reaches /cli; any other app gets the smaller MCP surface.
    if str(resource).rstrip("/") != expected:
        raise ClientError("this app asked for a different service")
    return AuthorizationRequest(
        client, redirect_uri, state, challenge, expected, _requested_scopes(client, params.get("scope"))
    )


def _requested_scopes(client: AgentClient, value: Any) -> tuple[str, ...]:
    if client.first_party:
        return (CLI,)
    asked = set(str(value or "").split())
    return tuple(scope for scope in MCP_SCOPES if scope in asked) or DEFAULT_MCP_SCOPES


def describe_request(request: AuthorizationRequest) -> dict[str, Any]:
    """What the approval page shows."""
    offered = (CLI,) if request.client.first_party else MCP_SCOPES
    return {
        "client_name": request.client.name,
        "client_host": request.client.host or None,
        "first_party": request.client.first_party,
        "returns_to": urlsplit(request.redirect_uri).hostname,
        "returns_to_this_computer": is_loopback(request.redirect_uri),
        "scopes": [
            {
                "name": scope,
                "text": SCOPE_TEXT[scope],
                "requested": scope in request.scopes,
                "required": scope in {READ, CLI},
            }
            for scope in offered
        ],
        "days": GRANT_LIFETIME.days,
    }


def _return_address(request: AuthorizationRequest, values: dict[str, str]) -> str:
    parts = urlsplit(request.redirect_uri)
    if request.state is not None:
        values["state"] = request.state
    values["iss"] = issuer()
    query = "&".join(item for item in (parts.query, urlencode(values)) if item)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


def _issue(
    db: Session, grant: AgentGrant, kind: str, token: str, lifetime: timedelta, binding: dict | None = None
) -> datetime:
    expires = min(_now() + lifetime, _aware(grant.expires_at))
    db.add(
        AgentToken(
            organization_id=grant.organization_id,
            grant_id=grant.id,
            kind=kind,
            token_digest=_digest(token),
            binding=binding or {},
            expires_at=expires,
        )
    )
    return expires


def decide(
    db: Session, principal: Principal, request: AuthorizationRequest, approve: bool, scopes: list[str]
) -> str:
    """Record the person's decision and return the address their browser goes back to."""
    if not approve:
        return _return_address(request, {"error": "access_denied"})
    if request.client.first_party:
        allowed: tuple[str, ...] = (CLI,)
    else:
        allowed = tuple(scope for scope in MCP_SCOPES if scope == READ or scope in scopes)
    grant = AgentGrant(
        organization_id=principal.organization_id,
        subject=principal.subject,
        client_id=request.client.client_id,
        client_name=request.client.name,
        client_host=request.client.host,
        resource=request.resource,
        scopes={"items": list(allowed)},
        window_calls=0,
        expires_at=_now() + GRANT_LIFETIME,
    )
    db.add(grant)
    db.flush()
    code = CODE_PREFIX + secrets.token_urlsafe(32)
    _issue(db, grant, "code", code, CODE_LIFETIME, {
        "redirect_uri": request.redirect_uri, "code_challenge": request.code_challenge,
    })
    record_audit(db, principal, "agent_access.approved", "agent_grant", grant.id, {
        "app": grant.client_name, "host": grant.client_host or None, "scopes": list(allowed),
    })
    db.commit()
    return _return_address(request, {"code": code})


def _token(db: Session, raw: Any, kind: str, prefix: str) -> tuple[AgentToken, AgentGrant] | None:
    if not isinstance(raw, str) or not raw.startswith(prefix) or len(raw) > 200:
        return None
    row = db.execute(
        select(AgentToken, AgentGrant)
        .join(AgentGrant, AgentGrant.id == AgentToken.grant_id)
        .where(AgentToken.token_digest == _digest(raw), AgentToken.kind == kind)
    ).first()
    return (row[0], row[1]) if row else None


def _live(grant: AgentGrant) -> bool:
    return grant.revoked_at is None and _aware(grant.expires_at) > _now()


def _member(db: Session, grant: AgentGrant) -> ProductUser | None:
    return db.scalar(
        select(ProductUser).where(
            ProductUser.subject == grant.subject,
            ProductUser.organization_id == grant.organization_id,
        )
    )


def _revoke(db: Session, grant: AgentGrant) -> None:
    grant.revoked_at = grant.revoked_at or _now()
    db.execute(
        delete(AgentToken)
        .where(AgentToken.grant_id == grant.id, AgentToken.kind == "access")
        .execution_options(synchronize_session=False)
    )
    db.commit()


def _use_once(db: Session, token: AgentToken) -> bool:
    """Mark a code or refresh token used. Of two requests at once, only one succeeds."""
    changed = db.execute(
        update(AgentToken)
        .where(AgentToken.id == token.id, AgentToken.used_at.is_(None))
        .values(used_at=_now())
        .execution_options(synchronize_session=False)
    )
    return changed.rowcount == 1


def _check_resource(grant: AgentGrant, form: dict[str, str]) -> None:
    resource = form.get("resource")
    if resource and resource.rstrip("/") != grant.resource:
        raise OAuthError("invalid_target", "this sign-in is for a different service")


def _token_pair(db: Session, grant: AgentGrant) -> dict[str, Any]:
    # The expiry is readable, so an expired token is refused without waking the database.
    # It is only a hint: every tool call checks the stored token.
    expires = int(time.time() + ACCESS_LIFETIME.total_seconds())
    access = f"{ACCESS_PREFIX}{expires}_{secrets.token_urlsafe(32)}"
    refresh = REFRESH_PREFIX + secrets.token_urlsafe(32)
    stored = _issue(db, grant, "access", access, ACCESS_LIFETIME)
    _issue(db, grant, "refresh", refresh, REFRESH_LIFETIME)
    return {
        "access_token": access,
        "token_type": "Bearer",
        "expires_in": max(1, int((stored - _now()).total_seconds())),
        "refresh_token": refresh,
        "scope": " ".join(grant.scopes["items"]),
    }


def exchange_code(db: Session, form: dict[str, str]) -> dict[str, Any]:
    refused = OAuthError("invalid_grant", "this sign-in code is invalid or expired; start again")
    found = _token(db, form.get("code"), "code", CODE_PREFIX)
    if found is None:
        raise refused
    token, grant = found
    if token.used_at is not None:
        # A code seen twice may have been stolen: end everything it gave.
        _revoke(db, grant)
        raise refused
    verifier = form.get("code_verifier", "")
    computed = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    if (
        not _live(grant)
        or _aware(token.expires_at) <= _now()
        or form.get("client_id") != grant.client_id
        or form.get("redirect_uri") != token.binding["redirect_uri"]
        or not _VERIFIER.fullmatch(verifier)
        or not hmac.compare_digest(computed, token.binding["code_challenge"])
        or _member(db, grant) is None
    ):
        raise refused
    _check_resource(grant, form)
    if not _use_once(db, token):
        db.rollback()
        raise refused
    grant.connected_at = _now()
    pair = _token_pair(db, grant)
    db.commit()
    return pair


def refresh_tokens(db: Session, form: dict[str, str]) -> dict[str, Any]:
    refused = OAuthError("invalid_grant", "this sign-in has ended; sign in again")
    found = _token(db, form.get("refresh_token"), "refresh", REFRESH_PREFIX)
    if found is None:
        raise refused
    token, grant = found
    if (
        not _live(grant)
        or _aware(token.expires_at) <= _now()
        or form.get("client_id") != grant.client_id
        or _member(db, grant) is None
    ):
        raise refused
    _check_resource(grant, form)
    first_use = token.used_at is None and _use_once(db, token)
    if not first_use:
        db.refresh(token)
        if token.used_at is None or _now() - _aware(token.used_at) > REFRESH_RETRY:
            # An old refresh token came back: someone else may hold a copy.
            _revoke(db, grant)
            raise refused
    pair = _token_pair(db, grant)
    db.execute(
        delete(AgentToken).where(
            AgentToken.grant_id == grant.id,
            AgentToken.expires_at < _now(),
        ).execution_options(synchronize_session=False)
    )
    db.commit()
    return pair


def revoke_token(db: Session, raw: str | None) -> None:
    """Sign out (RFC 7009). An unknown token is not an error."""
    found = _token(db, raw, "refresh", REFRESH_PREFIX) or _token(db, raw, "access", ACCESS_PREFIX)
    if found and found[1].revoked_at is None:
        grant = found[1]
        _revoke(db, grant)


def looks_current(raw: str) -> bool:
    """A well-formed access token whose stated expiry has not passed. Not proof that it is real."""
    expiry, separator, secret = raw.removeprefix(ACCESS_PREFIX).partition("_")
    return (
        raw.startswith(ACCESS_PREFIX)
        and bool(separator and secret)
        and expiry.isascii()
        and expiry.isdigit()
        and len(expiry) < 13
        and int(expiry) > time.time()
    )


@dataclass(frozen=True)
class AgentCaller:
    principal: Principal
    grant_id: str
    scopes: frozenset[str]
    within_limit: bool


def authenticate(db: Session, raw: str, resource: str) -> AgentCaller | None:
    """Who a stored, unexpired, unrevoked access token for this resource acts for."""
    if not looks_current(raw):
        return None
    found = _token(db, raw, "access", ACCESS_PREFIX)
    if found is None:
        return None
    token, grant = found
    if not _live(grant) or _aware(token.expires_at) <= _now() or grant.resource != resource:
        return None
    member = _member(db, grant)
    if member is None:
        return None
    now = _now()
    started = grant.window_started_at
    if started is None or now - _aware(started) >= timedelta(minutes=1):
        grant.window_started_at, grant.window_calls = now, 0
    grant.window_calls += 1
    grant.last_used_at = now
    within = grant.window_calls <= CALLS_PER_MINUTE
    db.commit()
    return AgentCaller(
        Principal(subject=member.subject, organization_id=member.organization_id, role=member.role),
        grant.id,
        frozenset(grant.scopes["items"]),
        within,
    )


def list_grants(db: Session, principal: Principal) -> list[dict[str, Any]]:
    """The apps this person connected that still work. Each member sees only their own."""
    grants = db.scalars(
        select(AgentGrant)
        .where(
            AgentGrant.organization_id == principal.organization_id,
            AgentGrant.subject == principal.subject,
            AgentGrant.connected_at.is_not(None),
            AgentGrant.revoked_at.is_(None),
            AgentGrant.expires_at > _now(),
        )
        .order_by(AgentGrant.created_at.desc(), AgentGrant.id.desc())
        .limit(100)
    )
    return [
        {
            "id": grant.id,
            "name": grant.client_name,
            "host": grant.client_host or None,
            "scopes": [{"name": scope, "text": SCOPE_TEXT[scope]} for scope in grant.scopes["items"]],
            # What the person may change here. The CLI has one fixed permission.
            "choices": [] if CLI in grant.scopes["items"] else [
                {"name": scope, "text": SCOPE_TEXT[scope], "required": scope == READ} for scope in MCP_SCOPES
            ],
            "connected_at": grant.connected_at,
            "last_used_at": grant.last_used_at,
            "expires_at": grant.expires_at,
        }
        for grant in grants
    ]


def _own_grant(db: Session, principal: Principal, grant_id: str) -> AgentGrant:
    grant = db.scalar(
        select(AgentGrant).where(
            AgentGrant.id == grant_id,
            AgentGrant.organization_id == principal.organization_id,
            AgentGrant.subject == principal.subject,
        )
    )
    if grant is None:
        raise KeyError("connected app not found")
    return grant


def change_scopes(db: Session, principal: Principal, grant_id: str, scopes: list[str]) -> None:
    """Change what a connected AI app may do. Its next call follows the new choice; its end date stays."""
    grant = _own_grant(db, principal, grant_id)
    if not _live(grant) or grant.connected_at is None:
        raise KeyError("connected app not found")
    if CLI in grant.scopes["items"] or not set(scopes) <= set(MCP_SCOPES):
        raise ValueError("this app cannot be given that permission")
    before = list(grant.scopes["items"])
    after = [scope for scope in MCP_SCOPES if scope == READ or scope in scopes]
    if after == before:
        return
    grant.scopes = {"items": after}
    record_audit(db, principal, "agent_access.changed", "agent_grant", grant.id, {
        "app": grant.client_name, "host": grant.client_host or None, "before": before, "scopes": after,
    })
    db.commit()


def disconnect(db: Session, principal: Principal, grant_id: str) -> None:
    grant = _own_grant(db, principal, grant_id)
    if grant.revoked_at is None:
        record_audit(db, principal, "agent_access.revoked", "agent_grant", grant.id, {"app": grant.client_name})
        _revoke(db, grant)
