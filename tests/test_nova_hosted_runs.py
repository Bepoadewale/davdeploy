"""Hosted Nova runs recorded in the evidence files, replayed against today's code.

Each run in tests/fixtures/nova_hosted_runs.json is a real hosted failure. These
checks keep the corpus in step with the evidence and make sure every recorded
failure class can still be reported by the generator's sanitized diagnostics.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from davdeploy.terraform_generation import (
    _ALLOWED_GENERATION_FAILURE_CODES,
    _ALLOWED_PYDANTIC_ERROR_CODES,
    _ALLOWED_VALIDATION_ISSUES,
)

from scripts.nova_run_corpus import extract_runs, load_fixture, main, report

ROOT = Path(__file__).resolve().parents[1]
RUNS = load_fixture()


def test_corpus_matches_the_evidence_files() -> None:
    assert extract_runs() == RUNS, "Run: python scripts/nova_run_corpus.py --update"
    assert main([]) == 0


def test_corpus_covers_the_v75_to_v79_failures() -> None:
    versions = {run["prompt_version"] for run in RUNS}
    assert {f"terraform-nova2-contract-v{n}" for n in range(75, 80)} <= versions


@pytest.mark.parametrize("run", RUNS, ids=[run["run_id"][:8] for run in RUNS])
def test_every_recorded_value_is_stated_in_its_evidence(run: dict) -> None:
    texts = [" ".join((ROOT / source).read_text(encoding="utf-8").split()) for source in run["sources"]]
    assert all(run["run_id"] in text for text in texts)
    assert any(run["prompt_version"] in text for text in texts)
    for field in ("input_tokens", "output_tokens", "latency_ms"):
        if run[field] is not None:
            assert any(f"{run[field]:,}" in text or str(run[field]) in text for text in texts), field


@pytest.mark.parametrize("run", RUNS, ids=[run["run_id"][:8] for run in RUNS])
def test_recorded_failure_classes_are_still_reportable(run: dict) -> None:
    reportable = set(_ALLOWED_PYDANTIC_ERROR_CODES) | set(_ALLOWED_VALIDATION_ISSUES)
    missing = set(run["feedback_codes"]) - reportable
    assert not missing, f"hosted failure classes no longer survive sanitizing: {sorted(missing)}"
    lower_codes = {code for code in run["terminal_codes"] if code.islower()}
    assert lower_codes <= set(_ALLOWED_GENERATION_FAILURE_CODES)


def test_report_prices_every_run_with_complete_tokens() -> None:
    rows = report(RUNS)
    assert sum(row["runs"] for row in rows) == len(RUNS)
    for row in rows:
        assert row["cost_complete"] is row["tokens_complete"]


def test_corpus_records_blueprint_runs_and_validated_proposals(tmp_path, monkeypatch) -> None:
    import scripts.nova_run_corpus as corpus

    evidence = tmp_path / "test999.md"
    evidence.write_text(
        "- Run `11111111-2222-4333-8444-555555555555` used `nova-blueprint-selection-v1` "
        "and returned a validated proposal after one attempt with 3,000 input and 200 output tokens.\n\n"
        "- Run `66666666-7777-4888-9999-000000000000` used `nova-blueprint-selection-v1` "
        "and failed with `NOVA_GENERATION_FAILED` after one attempt.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(corpus, "_evidence_files", lambda: [evidence])
    monkeypatch.setattr(corpus, "ROOT", tmp_path)
    runs = {run["run_id"][:8]: run for run in corpus.extract_runs()}
    assert runs["11111111"]["outcome"] == "succeeded"
    assert runs["11111111"]["prompt_version"] == "nova-blueprint-selection-v1"
    assert (runs["11111111"]["input_tokens"], runs["11111111"]["output_tokens"]) == (3000, 200)
    assert runs["66666666"]["outcome"] == "failed"
    [row] = corpus.report(list(runs.values()))
    assert (row["runs"], row["succeeded"]) == (2, 1)
