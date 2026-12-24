"""Hosted Nova generation runs recorded in docs/test and docs/tickets, as structured data.

Evidence files describe each hosted run in prose. This script extracts the runs
that name a run ID, one full prompt version (terraform-nova2-contract-vN or
nova-blueprint-selection-vN) and an explicit outcome: a failure, or "validated
proposal" with no failure stated, and writes them to tests/fixtures/nova_hosted_runs.json.
Fields the prose does not state unambiguously are left null; nothing is inferred.

    python scripts/nova_run_corpus.py            # check the fixture is current
    python scripts/nova_run_corpus.py --update   # rewrite the fixture
    python scripts/nova_run_corpus.py --report   # success rate and estimated cost per version
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api/src"))

from davdeploy.model_generation_report import (
    GenerationRun,
    summarize_generation_runs,
)

FIXTURE = ROOT / "tests/fixtures/nova_hosted_runs.json"
# Defaults match infrastructure/terraform/serverless-control-plane/variables.tf.
INPUT_PRICE_PER_MILLION_USD = 0.33
OUTPUT_PRICE_PER_MILLION_USD = 2.75

_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
_TERMINAL_CODES = (
    "NOVA_GENERATION_FAILED",
    "proposal_invalid",
    "provider_unavailable",
    "provider_timeout",
    "generation_timeout",
    "structured_response_invalid",
    "RECONCILIATION_REQUIRED",
    "GENERATION_ATTEMPT_ABANDONED",
)


def _feedback_codes() -> frozenset[str]:
    # Imported here so --report runs in a checkout without the project dependencies.
    from davdeploy.terraform_generation import (
        _ALLOWED_PYDANTIC_ERROR_CODES,
        _ALLOWED_VALIDATION_ISSUES,
    )

    return frozenset(_ALLOWED_PYDANTIC_ERROR_CODES) | frozenset(_ALLOWED_VALIDATION_ISSUES)


def _number(text: str) -> int:
    return int(text.replace(",", ""))


def _evidence_files() -> list[Path]:
    def order(path: Path) -> tuple[str, int]:
        digits = re.sub(r"\D", "", path.stem)
        return (path.parent.name, int(digits or 0))

    files = list((ROOT / "docs/test").glob("*.md")) + list((ROOT / "docs/tickets").glob("*.md"))
    return sorted(files, key=order)


def _mentions() -> dict[str, list[dict]]:
    feedback_codes = _feedback_codes()
    mentions: dict[str, list[dict]] = {}
    for path in _evidence_files():
        for block in re.split(r"\n\s*\n|\n- ", path.read_text(encoding="utf-8")):
            text = " ".join(block.split())
            run_ids = set(re.findall(rf"[Rr]un\s+`({_UUID})`", text))
            if len(run_ids) != 1:
                continue
            mentions.setdefault(run_ids.pop(), []).append(
                {
                    "source": path.relative_to(ROOT).as_posix(),
                    "prompts": re.findall(r"(?:terraform-nova2-contract|nova-blueprint-selection)-v\d+", text),
                    "validated": "validated proposal" in text.lower(),
                    "input": [
                        _number(a or b)
                        for a, b in re.findall(r"([\d,]+)\s+input\b|input tokens:\s+([\d,]+)", text)
                    ],
                    "output": [
                        _number(a or b)
                        for a, b in re.findall(
                            r"([\d,]+)\s+output\b|output tokens:\s+([\d,]+)", text
                        )
                    ],
                    "attempts": [
                        _WORDS.get(word) or int(word)
                        for word in re.findall(
                            r"\b(\d+|one|two|three|four|five|six)\s+(?:bounded\s+|Nova\s+)?attempts?\b",
                            text,
                        )
                    ],
                    "latency": [_number(x) for x in re.findall(r"([\d,]+)\s*ms\b", text)],
                    "terminal": [code for code in _TERMINAL_CODES if code in text],
                    "failed": bool(re.search(r"\bfail(?:ed|s)?\b|FAILED", text)),
                    "feedback": [
                        code
                        for code in re.findall(r"`([a-z][a-z0-9_]+)`", text)
                        if code in feedback_codes
                    ],
                }
            )
    return mentions


def _single(mentions: list[dict], key: str) -> int | None:
    values = {v for mention in mentions for v in mention[key]}
    return values.pop() if len(values) == 1 else None


def extract_runs() -> list[dict]:
    """Runs with one stated prompt version and an explicit failure, oldest prompt first."""
    runs = []
    for run_id, mentions in _mentions().items():
        prompts = {p for mention in mentions for p in mention["prompts"]}
        if len(prompts) != 1:
            continue
        failed = any(mention["failed"] or mention["terminal"] for mention in mentions)
        if not failed and not any(mention["validated"] for mention in mentions):
            continue

        runs.append(
            {
                "run_id": run_id,
                "prompt_version": prompts.pop(),
                "outcome": "failed" if failed else "succeeded",
                "terminal_codes": sorted({c for m in mentions for c in m["terminal"]}),
                "attempts": _single(mentions, "attempts"),
                "input_tokens": _single(mentions, "input"),
                "output_tokens": _single(mentions, "output"),
                "latency_ms": _single(mentions, "latency"),
                "feedback_codes": sorted({c for m in mentions for c in m["feedback"]}),
                "sources": sorted({m["source"] for m in mentions}),
            }
        )
    runs.sort(key=lambda r: (int(r["prompt_version"].rsplit("v", 1)[1]), r["run_id"]))
    return runs


def load_fixture() -> list[dict]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["runs"]


def report(runs: list[dict]) -> list[dict]:
    return summarize_generation_runs(
        (
            GenerationRun(
                prompt_version=run["prompt_version"],
                succeeded=run["outcome"] == "succeeded",
                attempts=run["attempts"],
                input_tokens=run["input_tokens"],
                output_tokens=run["output_tokens"],
            )
            for run in runs
        ),
        input_price_per_million_usd=INPUT_PRICE_PER_MILLION_USD,
        output_price_per_million_usd=OUTPUT_PRICE_PER_MILLION_USD,
    )


def _print_report() -> int:
    rows = report(load_fixture())
    print(
        "prompt_version                    runs  ok  mean_attempts  tokens_in  tokens_out  est_cost_usd"
    )
    for row in rows:
        print(
            f"{row['prompt_version']:<32} {row['runs']:>5} {row['succeeded']:>3}"
            f" {row['mean_attempts'] if row['mean_attempts'] is not None else '-':>14}"
            f" {row['input_tokens']:>10} {row['output_tokens']:>11}"
            f" {row['total_cost_usd'] if row['cost_complete'] else 'incomplete':>13}"
        )
    total = sum(r["runs"] for r in rows)
    ok = sum(r["succeeded"] for r in rows)
    print(f"{total} runs across {len(rows)} prompt versions; {ok} produced a validated proposal.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--update", action="store_true", help="rewrite the fixture")
    parser.add_argument("--report", action="store_true", help="print the per-version report")
    args = parser.parse_args(argv)
    if args.report:
        return _print_report()
    runs = extract_runs()
    if args.update:
        FIXTURE.write_text(
            json.dumps(
                {
                    "description": (
                        "Hosted Nova Terraform generation runs extracted from docs/test and "
                        "docs/tickets by scripts/nova_run_corpus.py. Null means the evidence "
                        "does not state the value unambiguously. Regenerate with --update."
                    ),
                    "runs": runs,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print(f"Wrote {len(runs)} runs to {FIXTURE.relative_to(ROOT)}.")
        return 0
    if runs != load_fixture():
        print(
            "tests/fixtures/nova_hosted_runs.json is out of date with the evidence files. "
            "Run: python scripts/nova_run_corpus.py --update",
            file=sys.stderr,
        )
        return 1
    print(f"Nova hosted run corpus is current ({len(runs)} runs).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
