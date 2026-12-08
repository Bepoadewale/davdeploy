"""Shared test configuration."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _local_fixture_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    """Most tests use local fixture identities, which are opt-in outside the test suite."""
    monkeypatch.setenv("DAVDEPLOY_LOCAL_FIXTURE_AUTH", "true")
