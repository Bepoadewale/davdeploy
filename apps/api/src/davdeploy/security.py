from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Protocol
from urllib.parse import urlsplit

import boto3
import jwt
from fastapi import Header, HTTPException, Request

from davdeploy.db import SessionLocal
from davdeploy.models import ProductUser


def local_signing_key() -> str:
    secret_arn = os.getenv("DAVDEPLOY_LOCAL_SIGNING_KEY_SECRET_ARN")
    if secret_arn:
        return str(boto3.client("secretsmanager").get_secret_value(SecretId=secret_arn)["SecretString"])
    return os.getenv("DAVDEPLOY_LOCAL_SIGNING_KEY", "local-development-only-change-me")


LOCAL_ISSUER = "davdeploy-local"
LOCAL_AUDIENCE = "davdeploy-api"
LOCAL_FIXTURE_AUTH_ENV = "DAVDEPLOY_LOCAL_FIXTURE_AUTH"


def local_fixture_auth_enabled() -> bool:
    """Local fixture identities exist only when explicitly enabled, and never in hosted mode."""
    if os.getenv("DAVDEPLOY_HOSTED_MODE", "false").lower() == "true":
        return False
    return os.getenv(LOCAL_FIXTURE_AUTH_ENV, "false").lower() == "true"


def require_local_fixture_auth() -> None:
    if not local_fixture_auth_enabled():
        raise HTTPException(
            404,
            f"local fixture login is disabled; set {LOCAL_FIXTURE_AUTH_ENV}=true for local use",
        )


@dataclass(frozen=True)
class Principal:
    subject: str
    organization_id: str
    role: str
    email: str | None = None
    email_verified: bool = False


@dataclass(frozen=True)
class IdentityClaims:
    """Provider-verified identity before davdeploy membership resolution."""

    subject: str
    email: str | None = None
    email_verified: bool = False


class IdentityVerifier(Protocol):
    """Converts a trusted bearer token into a tenant-bound principal."""

    def verify(self, token: str) -> Principal: ...

    def verify_claims(self, token: str) -> IdentityClaims: ...


LOCAL_USERS = {
    "founder": ("user-founder", "org-demo", "developer"),
    "administrator": ("user-administrator", "org-demo", "administrator"),
    # Keep the earlier fixture so existing local execution evidence remains reproducible.
    "operator": ("user-operator", "org-demo", "operator"),
    "other-tenant": ("user-other", "org-other", "developer"),
}


def issue_local_token(username: str) -> str:
    require_local_fixture_auth()
    if username not in LOCAL_USERS:
        raise HTTPException(401, "unknown local demo user")
    subject, organization_id, role = LOCAL_USERS[username]
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": subject,
            "org": organization_id,
            "role": role,
            "iss": LOCAL_ISSUER,
            "aud": LOCAL_AUDIENCE,
            "iat": now,
            "exp": now + timedelta(minutes=30),
        },
        local_signing_key(),
        algorithm="HS256",
    )


def principal_from_claims(payload: dict, *, server_membership: bool = False) -> Principal:
    if server_membership:
        with SessionLocal() as db:
            membership = db.query(ProductUser).filter(ProductUser.subject == payload["sub"]).one_or_none()
        if membership is None:
            raise HTTPException(403, "identity is not a member of an davdeploy workspace")
        return Principal(
            subject=membership.subject,
            organization_id=membership.organization_id,
            role=membership.role,
            email=payload.get("email"),
            email_verified=(
                payload.get("email_verified") is True
                or payload.get("email_verified") == "true"
            ),
        )
    role = payload["role"]
    if role not in {"developer", "operator", "administrator"}:
        raise HTTPException(403, "role not allowed")
    return Principal(subject=payload["sub"], organization_id=payload["org"], role=role)


class LocalIdentityVerifier:
    def verify_claims(self, token: str) -> IdentityClaims:
        payload = self._decode(token)
        return IdentityClaims(subject=payload["sub"])

    def verify(self, token: str) -> Principal:
        return principal_from_claims(self._decode(token))

    @staticmethod
    def _decode(token: str) -> dict:
        try:
            return jwt.decode(
                token,
                local_signing_key(),
                algorithms=["HS256"],
                issuer=LOCAL_ISSUER,
                audience=LOCAL_AUDIENCE,
                options={"require": ["sub", "org", "role", "exp"]},
            )
        except jwt.PyJWTError as error:
            raise HTTPException(401, "invalid signed identity") from error


class JwksIdentityVerifier:
    """Production adapter. It is not configured or called by the local demo."""

    def __init__(self, jwks_url: str, issuer: str, audience: str):
        self.client = jwt.PyJWKClient(jwks_url)
        self.issuer = issuer
        self.audience = audience

    def verify(self, token: str) -> Principal:
        return principal_from_claims(self._decode(token), server_membership=True)

    def verify_claims(self, token: str) -> IdentityClaims:
        payload = self._decode(token)
        verified = payload.get("email_verified") is True or payload.get("email_verified") == "true"
        return IdentityClaims(
            subject=payload["sub"],
            email=payload.get("email"),
            email_verified=verified,
        )

    def _decode(self, token: str) -> dict:
        try:
            key = self.client.get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                key.key,
                algorithms=["RS256", "ES256"],
                issuer=self.issuer,
                options={"require": ["sub", "exp"], "verify_aud": False},
            )
            token_audience = payload.get("aud", payload.get("client_id"))
            audiences = token_audience if isinstance(token_audience, list) else [token_audience]
            if self.audience not in audiences:
                raise jwt.InvalidAudienceError("token audience does not match")
            if "cognito-idp." in self.issuer and payload.get("token_use") != "id":
                raise jwt.InvalidTokenError("Cognito identity token is required")
        except jwt.PyJWTError as error:
            raise HTTPException(401, "invalid trusted identity") from error
        return payload


@lru_cache(maxsize=8)
def _shared_verifier(
    verifier: type[JwksIdentityVerifier], jwks_url: str, issuer: str, audience: str
) -> JwksIdentityVerifier:
    """Reuse one verifier so its key set is cached instead of downloaded on every request.

    PyJWKClient refreshes the key set after five minutes, and at once for an unknown key ID.
    """
    return verifier(jwks_url, issuer, audience)


def configured_verifier() -> IdentityVerifier:
    jwks_url = os.getenv("DAVDEPLOY_JWKS_URL")
    issuer = os.getenv("DAVDEPLOY_OIDC_ISSUER", "")
    if not jwks_url and issuer:
        parsed_issuer = urlsplit(issuer)
        cognito_host = parsed_issuer.hostname or ""
        if (
            parsed_issuer.scheme == "https"
            and cognito_host.endswith((".amazonaws.com", ".amazonaws.com.cn"))
            and cognito_host.startswith(("cognito-idp.", "issuer-cognito-idp."))
            and parsed_issuer.path
            and not parsed_issuer.query
            and not parsed_issuer.fragment
        ):
            jwks_url = f"{issuer.rstrip('/')}/.well-known/jwks.json"
    if jwks_url:
        audience = os.environ["DAVDEPLOY_OIDC_AUDIENCE"]
        return _shared_verifier(JwksIdentityVerifier, jwks_url, issuer, audience)
    if os.getenv("DAVDEPLOY_HOSTED_MODE", "false").lower() == "true":
        raise HTTPException(503, "hosted identity is not configured; JWKS/OIDC settings are required")
    if not local_fixture_auth_enabled():
        raise HTTPException(
            503,
            "identity is not configured; set JWKS/OIDC settings, or "
            f"{LOCAL_FIXTURE_AUTH_ENV}=true for local fixture identities",
        )
    return LocalIdentityVerifier()


# Set only by agent_access when it dispatches a request inside this process. A network
# caller controls headers, never the ASGI scope, so it cannot set or forge this.
DELEGATED_PRINCIPAL = "davdeploy.delegated_principal"


def delegated_principal(request: Request | None) -> Principal | None:
    """The person an app acts for, on a request agent_access already authorized."""
    value = request.scope.get(DELEGATED_PRINCIPAL) if request is not None else None
    return value if isinstance(value, Principal) else None


def verify_token(authorization: str = Header(...), request: Request = None) -> Principal:  # type: ignore[assignment]
    delegated = delegated_principal(request)
    if delegated is not None:
        return delegated
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "bearer token required")
    return configured_verifier().verify(authorization.removeprefix("Bearer "))


def verify_identity_token(authorization: str = Header(...)) -> IdentityClaims:
    """Verify provider identity without granting tenant or role authority."""
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "bearer token required")
    return configured_verifier().verify_claims(authorization.removeprefix("Bearer "))
