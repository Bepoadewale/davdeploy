"""Model limits stated in docs/architecture/nova-2-lite.md must match the code.

PR #625 raised the hosted semantic attempt limit to 5 while the doc still said 2.
These checks make that kind of drift fail CI.
"""

from __future__ import annotations

import re
from pathlib import Path

from davdeploy import intent, model_gateway, service, terraform_generation

ROOT = Path(__file__).resolve().parents[1]
DOC = " ".join((ROOT / "docs/architecture/nova-2-lite.md").read_text(encoding="utf-8").split())
WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def _documented(pattern: str) -> int:
    match = re.search(pattern, DOC)
    assert match, f"documented limit not found: {pattern}"
    value = match.group(1)
    return WORDS.get(value) or int(value)


def _getenv_default(module: object, name: str) -> str:
    source = Path(module.__file__).read_text(encoding="utf-8")  # type: ignore[attr-defined]
    defaults = set(re.findall(rf'os\.getenv\(\s*"{name}",\s*"([^"]*)"\s*\)', source))
    assert len(defaults) == 1, (name, defaults)
    return defaults.pop()


def test_semantic_attempts_and_deadline_match_the_doc() -> None:
    assert _documented(r"service runs Terraform proposal generation with (\d+) semantic attempts") == (
        terraform_generation.HOSTED_SEMANTIC_ATTEMPTS
    )
    assert _documented(r"the generator's maximum of (\d+)") == terraform_generation.MAX_SEMANTIC_ATTEMPTS
    assert _documented(r"under a (\d+)-second total deadline") == (
        terraform_generation.DEFAULT_TOTAL_TIMEOUT_SECONDS
    )
    assert service.HOSTED_SEMANTIC_ATTEMPTS is terraform_generation.HOSTED_SEMANTIC_ATTEMPTS
    assert terraform_generation.HOSTED_SEMANTIC_ATTEMPTS <= terraform_generation.MAX_SEMANTIC_ATTEMPTS


def test_json_repair_attempts_match_the_doc() -> None:
    assert _documented(r"permits (\w+) bounded JSON-format repair attempt") == (
        model_gateway.JSON_REPAIR_ATTEMPTS
    )


def test_configuration_block_matches_code_defaults() -> None:
    for name, module in (
        ("DAVDEPLOY_MODEL_MAX_OUTPUT_TOKENS", intent),
        ("DAVDEPLOY_MODEL_TIMEOUT_SECONDS", intent),
        ("DAVDEPLOY_MODEL_TIMEOUT_SECONDS", model_gateway),
        ("DAVDEPLOY_INTENT_SCHEMA_REPAIR_ATTEMPTS", intent),
    ):
        documented = _documented(rf"{name}=(\d+)")
        assert int(_getenv_default(module, name)) == documented, name


def test_hosted_intent_repair_default_matches_the_doc() -> None:
    variables = (ROOT / "infrastructure/terraform/serverless-control-plane/variables.tf").read_text()
    match = re.search(
        r'variable "nova_intent_schema_repair_attempts" \{[^}]*?default\s+=\s+(\d+)', variables
    )
    assert match
    assert int(match.group(1)) == _documented(r"DAVDEPLOY_INTENT_SCHEMA_REPAIR_ATTEMPTS=(\d+)")
