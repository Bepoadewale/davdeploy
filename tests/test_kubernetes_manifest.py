"""The Kubernetes base manifest must run the API in hosted mode."""

from __future__ import annotations

import re
from pathlib import Path

DEPLOYMENT = Path(__file__).resolve().parents[1] / "infrastructure/kubernetes/base/deployment.yaml"


def test_api_deployment_sets_hosted_mode() -> None:
    # Hosted mode makes missing OIDC settings fail with 503 and disables local fixture identities.
    text = DEPLOYMENT.read_text(encoding="utf-8")
    assert re.search(r'name:\s*DAVDEPLOY_HOSTED_MODE,\s*value:\s*"true"', text)
    assert "DAVDEPLOY_LOCAL_FIXTURE_AUTH" not in text
