"""Small authenticated REST client shared by the CLI and MCP server."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from typing import Any

import httpx

API_CONTRACT_VERSION = "v1"


RETRY_DELAYS_SECONDS = (2, 5, 10)


class ProductApiClient:
    def __init__(
        self,
        base_url: str,
        token: str | Callable[[], str | None],
        client: httpx.Client | None = None,
        retry_delays: tuple[float, ...] = RETRY_DELAYS_SECONDS,
    ):
        self.base_url = base_url.rstrip("/")
        # A callable gives the current token on every request: a long-lived client (the MCP
        # server) outlives one signed-in session token, which the provider refreshes.
        self.token = token
        self.sleep = time.sleep
        self.retry_delays = retry_delays
        # Planning asks Nova for an architecture, which can take a minute.
        self.client = client or httpx.Client(timeout=180)

    def request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        idempotent: bool = False,
        retry_safe: bool = False,
        idempotency_key: str | None = None,
    ) -> Any:
        headers = {
            "Authorization": f"Bearer {self.token() if callable(self.token) else self.token}",
            "Accept": f"application/vnd.davdeploy.{API_CONTRACT_VERSION}+json",
            "X-davdeploy-Client-Contract": API_CONTRACT_VERSION,
        }
        if idempotent:
            # One key per call: a retried request is the same request, never a second plan.
            headers["Idempotency-Key"] = idempotency_key or f"cli-{uuid.uuid4()}"
            if (
                isinstance(payload, dict)
                and "idempotency_key" not in payload
                and path == "/api/v1/intents"
            ):
                payload = {**payload, "idempotency_key": headers["Idempotency-Key"]}
        elif idempotency_key is not None:
            raise ValueError("idempotency_key requires idempotent=True")
        # A read, a read-only check, or a request with its Idempotency-Key is safe to repeat when
        # the gateway answers 502/503/504 (an API instance busy past API Gateway's 29 s limit).
        repeatable = method == "GET" or idempotent or retry_safe
        for delay in (*self.retry_delays, None):
            response = self.client.request(
                method, f"{self.base_url}{path}", headers=headers, json=payload
            )
            if not (repeatable and delay is not None and response.status_code in {502, 503, 504}):
                break
            self.sleep(delay)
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
