"""Local fixture identities are off unless explicitly enabled, and never in hosted mode."""

from __future__ import annotations

import pytest
from davdeploy import security
from davdeploy.main import app
from fastapi import HTTPException
from fastapi.testclient import TestClient


@pytest.fixture
def no_identity_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("DAVDEPLOY_JWKS_URL", "DAVDEPLOY_OIDC_ISSUER", "DAVDEPLOY_HOSTED_MODE"):
        monkeypatch.delenv(name, raising=False)


def login() -> int:
    return TestClient(app).post("/api/v1/auth/local-login", json={"username": "founder"}).status_code


@pytest.mark.usefixtures("no_identity_provider")
@pytest.mark.parametrize("setting", [None, "false", "0", "yes"])
def test_local_fixture_auth_is_off_unless_exactly_enabled(
    monkeypatch: pytest.MonkeyPatch, setting: str | None
) -> None:
    if setting is None:
        monkeypatch.delenv(security.LOCAL_FIXTURE_AUTH_ENV, raising=False)
    else:
        monkeypatch.setenv(security.LOCAL_FIXTURE_AUTH_ENV, setting)

    assert security.local_fixture_auth_enabled() is False
    assert login() == 404
    with pytest.raises(HTTPException) as issued:
        security.issue_local_token("founder")
    assert issued.value.status_code == 404
    with pytest.raises(HTTPException) as verifier:
        security.configured_verifier()
    assert verifier.value.status_code == 503


@pytest.mark.usefixtures("no_identity_provider")
def test_token_minted_with_the_default_key_is_rejected_when_not_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = security.issue_local_token("administrator")
    monkeypatch.delenv(security.LOCAL_FIXTURE_AUTH_ENV)

    with pytest.raises(HTTPException) as error:
        security.verify_token(f"Bearer {token}")
    assert error.value.status_code == 503


@pytest.mark.usefixtures("no_identity_provider")
def test_hosted_mode_overrides_the_local_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DAVDEPLOY_HOSTED_MODE", "true")
    monkeypatch.setenv(security.LOCAL_FIXTURE_AUTH_ENV, "true")

    assert security.local_fixture_auth_enabled() is False
    assert login() == 404
    with pytest.raises(HTTPException):
        security.issue_local_token("founder")


@pytest.mark.usefixtures("no_identity_provider")
def test_explicit_opt_in_allows_local_login_and_verification() -> None:
    response = TestClient(app).post("/api/v1/auth/local-login", json={"username": "founder"})

    assert response.status_code == 200
    principal = security.verify_token(f"Bearer {response.json()['access_token']}")
    assert principal.subject == "user-founder"
