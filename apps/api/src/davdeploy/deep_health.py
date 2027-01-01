"""A health check that exercises what real requests need.

On 1 January 2027 /healthz stayed green while every authenticated request
failed: the API could no longer read a secret. This check runs a real query
through the database session and reads every secret and SecureString the
deployment is configured with, using the API's own role. It reports only the
name of each check and whether it passed, never a value or an error text.

A pass is cached for a short time per instance, so external checkers every
30 seconds cost a handful of reads a minute. A failure is never cached.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from typing import Any

from sqlalchemy import text

SECRET_SETTINGS = (
    "DAVDEPLOY_GITHUB_APP_CREDENTIAL_SECRET_ARN",
    "DAVDEPLOY_GITHUB_APP_OAUTH_SECRET_ARN",
    "DAVDEPLOY_LOCAL_SIGNING_KEY_SECRET_ARN",
)
PARAMETER_SETTINGS = (
    "DAVDEPLOY_EDGE_ORIGIN_TOKEN_SSM_PARAMETER",
    "DAVDEPLOY_RESEND_API_KEY_SSM_PARAMETER",
)
PASS_CACHE_SECONDS = 60.0


class DeepHealth:
    def __init__(
        self,
        session_factory: Callable[[], Any] | None = None,
        secrets_client: Callable[[], Any] | None = None,
        ssm_client: Callable[[], Any] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._session_factory = session_factory
        self._secrets_client = secrets_client
        self._ssm_client = ssm_client
        self._clock = clock
        self._passed_until = 0.0
        self._last: dict[str, str] = {}
        self._lock = threading.Lock()

    def _session(self) -> Any:
        if self._session_factory is not None:
            return self._session_factory()
        from davdeploy.db import SessionLocal

        return SessionLocal()

    def _client(self, factory: Callable[[], Any] | None, service: str) -> Any:
        if factory is not None:
            return factory()
        import boto3

        return boto3.client(service)

    def _database(self) -> None:
        session = self._session()
        try:
            # A table the API reads on every workspace request, not just SELECT 1:
            # the migrations must have run and the schema must be readable.
            session.execute(text("SELECT count(*) FROM organizations WHERE 1 = 0")).scalar()
        finally:
            session.close()

    def run(self) -> tuple[bool, dict[str, str]]:
        """Return (healthy, {check name: "ok" | "failed"})."""
        if self._clock() < self._passed_until:
            return True, dict(self._last)
        with self._lock:
            if self._clock() < self._passed_until:
                return True, dict(self._last)
            results: dict[str, str] = {}
            checks: list[tuple[str, Callable[[], None]]] = [("database", self._database)]
            secret_names = [(key, os.environ.get(key, "")) for key in SECRET_SETTINGS]
            parameter_names = [(key, os.environ.get(key, "")) for key in PARAMETER_SETTINGS]
            if any(value for _, value in secret_names):
                secrets = self._client(self._secrets_client, "secretsmanager")
                for key, value in secret_names:
                    if value:
                        checks.append(
                            (
                                _label(key),
                                lambda value=value: secrets.get_secret_value(SecretId=value),
                            )
                        )
            if any(value for _, value in parameter_names):
                ssm = self._client(self._ssm_client, "ssm")
                for key, value in parameter_names:
                    if value:
                        checks.append(
                            (
                                _label(key),
                                lambda value=value: ssm.get_parameter(
                                    Name=value, WithDecryption=True
                                ),
                            )
                        )
            for name, check in checks:
                try:
                    check()
                except Exception:  # noqa: BLE001 - any failure is unhealthy; its text may hold an ARN
                    results[name] = "failed"
                else:
                    results[name] = "ok"
            healthy = all(value == "ok" for value in results.values())
            self._last = results
            self._passed_until = self._clock() + PASS_CACHE_SECONDS if healthy else 0.0
            return healthy, dict(results)


def _label(setting: str) -> str:
    name = setting.removeprefix("DAVDEPLOY_")
    for suffix in ("_SECRET_ARN", "_SSM_PARAMETER"):
        name = name.removesuffix(suffix)
    return name.lower().replace("_", "-")


DEEP_HEALTH = DeepHealth()
