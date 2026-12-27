"""Small authenticated REST client shared by the CLI and MCP server."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

import httpx

API_CONTRACT_VERSION = "v1"


class ProductApiClient:
    def __init__(self, base_url: str, token: str | Callable[[], str | None], client: httpx.Client | None = None):
        self.base_url = base_url.rstrip("/")
        # A callable gives the current token on every request: a long-lived client (the MCP
        # server) outlives one signed-in session token, which the provider refreshes.
        self.token = token
        # Planning asks Nova for an architecture, which can take a minute.
        self.client = client or httpx.Client(timeout=180)

    def request(
        self, method: str, path: str, payload: dict[str, Any] | None = None, *, idempotent: bool = False
    ) -> Any:
        headers = {
            "Authorization": f"Bearer {self.token() if callable(self.token) else self.token}",
            "Accept": f"application/vnd.davdeploy.{API_CONTRACT_VERSION}+json",
            "X-davdeploy-Client-Contract": API_CONTRACT_VERSION,
        }
        if idempotent:
            # One key per call: a retried request is the same request, never a second plan.
            headers["Idempotency-Key"] = f"cli-{uuid.uuid4()}"
            if isinstance(payload, dict) and "idempotency_key" not in payload and path == "/api/v1/intents":
                payload = {**payload, "idempotency_key": headers["Idempotency-Key"]}
        response = self.client.request(method, f"{self.base_url}{path}", headers=headers, json=payload)
        try:
            body = response.json()
        except ValueError:
            body = {"detail": response.text}
        if response.is_error:
            detail = (
                body.get("detail", response.reason_phrase) if isinstance(body, dict) else str(body)
            )
            raise RuntimeError(f"davdeploy API {response.status_code}: {detail}")
        return body
