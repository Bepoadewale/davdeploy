"""Cognito pre-sign-up trigger: a human check on self sign-up, and safe Google linking."""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from typing import Any

import boto3

TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
_turnstile_secret: str | None = None


def _secret() -> str | None:
    """The Turnstile secret from SSM, or None while the check is not configured."""
    global _turnstile_secret
    name = os.getenv("DAVDEPLOY_TURNSTILE_SECRET_PARAMETER", "").strip()
    if not name:
        return None
    if _turnstile_secret is None:
        parameter = boto3.client("ssm").get_parameter(Name=name, WithDecryption=True)
        _turnstile_secret = str(parameter["Parameter"]["Value"]).strip()
    return _turnstile_secret


def verify_turnstile(token: str, secret: str) -> bool:
    body = urllib.parse.urlencode({"secret": secret, "response": token}).encode()
    request = urllib.request.Request(TURNSTILE_VERIFY_URL, data=body, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            result = json.loads(response.read().decode() or "{}")
    except (OSError, ValueError):
        return False
    return result.get("success") is True


def _require_human(event: dict[str, Any]) -> None:
    secret = _secret()
    if secret is None:
        return
    validation = (event.get("request") or {}).get("validationData") or {}
    token = str(validation.get("turnstile_token") or "").strip()
    if not token or len(token) > 2048 or not verify_turnstile(token, secret):
        raise ValueError("Complete the human check on the sign-up form and try again.")


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    if event.get("triggerSource") == "PreSignUp_SignUp":
        _require_human(event)
        return event
    if event.get("triggerSource") != "PreSignUp_ExternalProvider":
        return event
    attributes = event.get("request", {}).get("userAttributes", {})
    email = str(attributes.get("email", "")).strip().lower()
    verified = str(attributes.get("email_verified", "")).lower() == "true"
    username = str(event.get("userName", ""))
    if not email or not verified or "_" not in username:
        raise ValueError("external identity requires a verified email")

    provider, provider_user_id = username.split("_", 1)
    if provider.lower() != "google":
        raise ValueError("only the configured Google identity provider can be linked")

    client = boto3.client("cognito-idp")
    users = client.list_users(
        UserPoolId=event["userPoolId"],
        Filter=f'email = "{email}"',
        Limit=2,
    ).get("Users", [])
    native = next(
        (user for user in users if user.get("Username") and "_" not in user["Username"]),
        None,
    )
    if native:
        client.admin_link_provider_for_user(
            UserPoolId=event["userPoolId"],
            DestinationUser={
                "ProviderName": "Cognito",
                "ProviderAttributeValue": native["Username"],
            },
            SourceUser={
                "ProviderName": "Google",
                "ProviderAttributeName": "Cognito_Subject",
                "ProviderAttributeValue": provider_user_id,
            },
        )
    event.setdefault("response", {})["autoConfirmUser"] = True
    event["response"]["autoVerifyEmail"] = True
    return event
