"""Self sign-up passes a Cloudflare Turnstile check once its secret is configured."""

from __future__ import annotations

import pytest
from davdeploy import lambda_cognito_link as trigger


def sign_up(token: str | None = None) -> dict:
    request: dict = {"userAttributes": {"email": "person@example.com"}}
    if token is not None:
        request["validationData"] = {"turnstile_token": token}
    return {
        "triggerSource": "PreSignUp_SignUp",
        "userPoolId": "pool",
        "userName": "u",
        "request": request,
    }


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(trigger, "_turnstile_secret", "secret-key")
    monkeypatch.setenv("DAVDEPLOY_TURNSTILE_SECRET_PARAMETER", "/davdeploy/turnstile-secret")
    calls: list[tuple[str, str]] = []

    def verify(token, secret):
        calls.append((token, secret))
        return token == "good"

    monkeypatch.setattr(trigger, "verify_turnstile", verify)
    return calls


def test_sign_up_is_unchecked_until_a_secret_is_configured(monkeypatch):
    monkeypatch.delenv("DAVDEPLOY_TURNSTILE_SECRET_PARAMETER", raising=False)
    event = sign_up()
    assert trigger.handler(event, None) is event


def test_sign_up_with_a_valid_token_continues(configured):
    event = sign_up("good")
    assert trigger.handler(event, None) is event
    assert configured == [("good", "secret-key")]


@pytest.mark.parametrize("token", [None, "", "bad", "x" * 3000])
def test_sign_up_without_a_valid_token_is_refused(configured, token):
    with pytest.raises(ValueError, match="human check"):
        trigger.handler(sign_up(token), None)


def test_verification_fails_closed_when_cloudflare_is_unreachable(monkeypatch):
    def unreachable(*_args, **_kwargs):
        raise OSError("network")

    monkeypatch.setattr(trigger.urllib.request, "urlopen", unreachable)
    assert trigger.verify_turnstile("token", "secret") is False


def test_verification_posts_the_token_and_secret(monkeypatch):
    seen = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            return b'{"success": true}'

    def fake(request, timeout):
        seen["url"], seen["body"], seen["timeout"] = request.full_url, request.data, timeout
        return Response()

    monkeypatch.setattr(trigger.urllib.request, "urlopen", fake)
    assert trigger.verify_turnstile("tok", "sec") is True
    assert seen["url"] == trigger.TURNSTILE_VERIFY_URL
    assert seen["body"] == b"secret=sec&response=tok"


def test_admin_created_users_and_google_linking_are_not_checked(configured):
    event = {"triggerSource": "PreSignUp_AdminCreateUser", "request": {}}
    assert trigger.handler(event, None) is event
    assert configured == []
