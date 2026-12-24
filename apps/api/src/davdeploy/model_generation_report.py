"""Success rate and cost of Nova plan generation, per prompt version.

Two prompt families count: free-form Terraform generation
(``terraform-nova2-contract-vN``) and bounded blueprint selection
(``nova-blueprint-selection-vN``), which replaced it for hosted plans in PR #678.

A generation run is one bounded request that ends in a validated proposal or a
failure. Its cost covers every attempt in that run, failed attempts included.
Cost per successful plan divides all spend for a prompt version, failed runs
included, by the number of runs that produced a validated proposal.

This module has no database or provider access; callers pass it run records.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

TERRAFORM_PROMPT_PREFIX = "terraform-nova2-contract-v"
BLUEPRINT_PROMPT_PREFIX = "nova-blueprint-selection-v"
GENERATION_PROMPT_PREFIXES = (TERRAFORM_PROMPT_PREFIX, BLUEPRINT_PROMPT_PREFIX)


def is_generation_prompt(prompt_version: object) -> bool:
    return isinstance(prompt_version, str) and prompt_version.startswith(GENERATION_PROMPT_PREFIXES)


@dataclass(frozen=True)
class GenerationRun:
    prompt_version: str
    succeeded: bool
    attempts: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: float | None = None


def run_cost_usd(
    run: GenerationRun,
    *,
    input_price_per_million_usd: float | None,
    output_price_per_million_usd: float | None,
) -> float | None:
    """Recorded cost, else a token-based estimate when prices and tokens are known."""
    if run.estimated_cost_usd is not None:
        return run.estimated_cost_usd
    if (
        input_price_per_million_usd is None
        or output_price_per_million_usd is None
        or run.input_tokens is None
        or run.output_tokens is None
    ):
        return None
    return (
        run.input_tokens * input_price_per_million_usd
        + run.output_tokens * output_price_per_million_usd
    ) / 1_000_000


def _version_number(prompt_version: str) -> tuple[int, int, str]:
    """Terraform versions first, then blueprint versions, each in numeric order."""
    for family, prefix in enumerate(GENERATION_PROMPT_PREFIXES):
        suffix = prompt_version.removeprefix(prefix)
        if suffix != prompt_version and suffix.isdigit():
            return (family, int(suffix), "")
    return (-1, -1, prompt_version)


def summarize_generation_runs(
    runs: Iterable[GenerationRun],
    *,
    input_price_per_million_usd: float | None = None,
    output_price_per_million_usd: float | None = None,
) -> list[dict[str, Any]]:
    """One row per prompt version, oldest first."""
    grouped: dict[str, list[GenerationRun]] = {}
    for run in runs:
        grouped.setdefault(run.prompt_version, []).append(run)
    rows = []
    for prompt_version in sorted(grouped, key=_version_number):
        items = grouped[prompt_version]
        succeeded = sum(1 for run in items if run.succeeded)
        attempts = [run.attempts for run in items if run.attempts is not None]
        costs = [
            run_cost_usd(
                run,
                input_price_per_million_usd=input_price_per_million_usd,
                output_price_per_million_usd=output_price_per_million_usd,
            )
            for run in items
        ]
        cost_complete = all(cost is not None for cost in costs)
        total_cost = round(sum(cost for cost in costs if cost is not None), 6)
        rows.append(
            {
                "prompt_version": prompt_version,
                "runs": len(items),
                "succeeded": succeeded,
                "failed": len(items) - succeeded,
                "success_rate": round(succeeded / len(items), 4),
                "mean_attempts": round(sum(attempts) / len(attempts), 2) if attempts else None,
                "input_tokens": sum(run.input_tokens or 0 for run in items),
                "output_tokens": sum(run.output_tokens or 0 for run in items),
                "tokens_complete": all(
                    run.input_tokens is not None and run.output_tokens is not None
                    for run in items
                ),
                "total_cost_usd": total_cost,
                "cost_complete": cost_complete,
                "cost_per_successful_plan_usd": (
                    round(total_cost / succeeded, 6) if succeeded and cost_complete else None
                ),
            }
        )
    return rows
