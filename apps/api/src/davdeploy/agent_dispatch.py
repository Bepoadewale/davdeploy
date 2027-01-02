"""Run one of this API's own routes for a person an app acts for, inside this process.

The route's validation, tenant checks, role checks and policy all apply exactly as they do for the
website. The app's token is never passed on: the route receives the person's identity through the
ASGI scope, which no network caller can set.
"""

from __future__ import annotations

from typing import Any

import anyio
import httpx

from davdeploy.security import DELEGATED_PRINCIPAL, Principal

INTERNAL_ORIGIN = "http://davdeploy.internal"
_FORWARDED = ("accept", "content-type", "idempotency-key", "x-davdeploy-client-contract")


async def dispatch(
    application: Any, principal: Principal, method: str, target: str, headers: Any, content: bytes
) -> httpx.Response:
    async def delegated(scope: Any, receive: Any, send: Any) -> None:
        await application({**scope, DELEGATED_PRINCIPAL: principal}, receive, send)

    forwarded = {name: headers[name] for name in _FORWARDED if headers.get(name)}
    # Routes require the header to be present; the scope, not this value, carries the identity.
    forwarded["authorization"] = "Delegated"
    transport = httpx.ASGITransport(app=delegated, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url=INTERNAL_ORIGIN) as client:
        return await client.request(method, target, headers=forwarded, content=content)


class DelegatedTransport(httpx.BaseTransport):
    """Lets the synchronous ProductApiClient, on a worker thread, call this application."""

    def __init__(self, application: Any, principal: Principal):
        self.application = application
        self.principal = principal

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        content = request.read()
        target = request.url.raw_path.decode("ascii")
        result = anyio.from_thread.run(
            dispatch, self.application, self.principal, request.method, target, request.headers, content
        )
        return httpx.Response(
            result.status_code,
            headers={"content-type": result.headers.get("content-type", "application/json")},
            content=result.content,
        )
