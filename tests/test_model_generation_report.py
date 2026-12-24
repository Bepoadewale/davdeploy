"""Nova generation success rate and cost per prompt version, failed attempts included."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from davdeploy.model_generation_report import (
    GenerationRun,
    run_cost_usd,
    summarize_generation_runs,
)
from davdeploy.models import UsageRecord

from tests.test_product import founder, make_service

ROOT = Path(__file__).resolve().parents[1]
V = "terraform-nova2-contract-v"


def test_cost_per_successful_plan_includes_failed_runs() -> None:
    runs = [
        GenerationRun(f"{V}7", succeeded=False, attempts=5, estimated_cost_usd=0.04),
        GenerationRun(f"{V}7", succeeded=False, attempts=5, estimated_cost_usd=0.05),
        GenerationRun(f"{V}7", succeeded=True, attempts=2, estimated_cost_usd=0.01),
    ]
    [row] = summarize_generation_runs(runs)
    assert row["runs"] == 3
    assert row["succeeded"] == 1
    assert row["success_rate"] == pytest.approx(0.3333)
    assert row["mean_attempts"] == 4.0
    assert row["total_cost_usd"] == pytest.approx(0.10)
    assert row["cost_per_successful_plan_usd"] == pytest.approx(0.10)


def test_no_success_means_no_cost_per_plan_and_unknown_cost_is_not_zero() -> None:
    rows = summarize_generation_runs(
        [
            GenerationRun(f"{V}10", succeeded=False, input_tokens=100, output_tokens=10),
            GenerationRun(f"{V}9", succeeded=True),
        ]
    )
    assert [row["prompt_version"] for row in rows] == [f"{V}9", f"{V}10"]
    assert rows[1]["cost_per_successful_plan_usd"] is None
    assert rows[1]["cost_complete"] is False
    assert rows[0]["tokens_complete"] is False
    assert rows[0]["cost_per_successful_plan_usd"] is None


def test_token_prices_estimate_cost_when_no_cost_was_recorded() -> None:
    # Ticket 625's failed run: 50,551 input and 11,460 output tokens.
    run = GenerationRun(f"{V}78", succeeded=False, input_tokens=50_551, output_tokens=11_460)
    cost = run_cost_usd(run, input_price_per_million_usd=0.33, output_price_per_million_usd=2.75)
    assert cost == pytest.approx(0.04819683)
    assert run_cost_usd(run, input_price_per_million_usd=None, output_price_per_million_usd=2.75) is None


def test_service_report_uses_recorded_usage_for_successes_and_failures() -> None:
    service, db = make_service()
    principal = founder()
    for detail, tokens in (
        ({"failure": "generation_failed", "attempt_count": 5, "estimated_cost_usd": 0.05}, (60_000, 12_000)),
        ({"attempt_count": 2, "estimated_cost_usd": 0.02}, (20_000, 4_000)),
    ):
        service._record_model_usage(
            principal,
            {
                "provider": "bedrock",
                "model": "us.amazon.nova-2-lite-v1:0",
                "prompt_version": f"{V}200",
                "usage": {"input_tokens": tokens[0], "output_tokens": tokens[1]},
                **detail,
            },
        )
    service._record_model_usage(
        principal, {"prompt_version": "intent-nova2-v1", "usage": {"input_tokens": 1}}
    )
    db.commit()
    assert db.query(UsageRecord).count() == 9
    [row] = service.model_generation_report(principal)
    assert row["prompt_version"] == f"{V}200"
    assert (row["runs"], row["succeeded"], row["failed"]) == (2, 1, 1)
    assert (row["input_tokens"], row["output_tokens"]) == (80_000, 16_000)
    assert row["total_cost_usd"] == pytest.approx(0.07)
    assert row["cost_per_successful_plan_usd"] == pytest.approx(0.07)


def test_blueprint_selection_runs_are_reported_after_terraform_versions() -> None:
    rows = summarize_generation_runs(
        [
            GenerationRun("nova-blueprint-selection-v2", True, estimated_cost_usd=0.002),
            GenerationRun("nova-blueprint-selection-v1", False, estimated_cost_usd=0.001),
            GenerationRun("nova-blueprint-selection-v1", True, estimated_cost_usd=0.001),
            GenerationRun(f"{V}114", False, estimated_cost_usd=0.05),
        ]
    )
    assert [row["prompt_version"] for row in rows] == [
        f"{V}114",
        "nova-blueprint-selection-v1",
        "nova-blueprint-selection-v2",
    ]
    assert rows[1]["cost_per_successful_plan_usd"] == pytest.approx(0.002)


def test_service_report_counts_hosted_blueprint_selection() -> None:
    from davdeploy.nova_blueprint_selection import NOVA_BLUEPRINT_SELECTION_PROMPT_VERSION

    service, db = make_service()
    principal = founder()
    service._record_model_usage(
        principal,
        {
            "provider": "bedrock",
            "prompt_version": NOVA_BLUEPRINT_SELECTION_PROMPT_VERSION,
            "usage": {"input_tokens": 3_000, "output_tokens": 200},
            "attempt_count": 1,
        },
    )
    db.commit()
    [row] = service.model_generation_report(principal)
    assert row["prompt_version"] == NOVA_BLUEPRINT_SELECTION_PROMPT_VERSION
    assert (row["runs"], row["succeeded"]) == (1, 1)


def test_hosted_control_plane_prices_nova_tokens_from_a_named_catalog() -> None:
    variables = (ROOT / "infrastructure/terraform/serverless-control-plane/variables.tf").read_text()
    main = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    for name in (
        "DAVDEPLOY_NOVA_INPUT_PRICE_PER_MILLION_USD",
        "DAVDEPLOY_NOVA_OUTPUT_PRICE_PER_MILLION_USD",
        "DAVDEPLOY_NOVA_PRICING_CATALOG_VERSION",
    ):
        assert re.search(rf"^\s+{name}\s+=", main, re.MULTILINE), name
    assert re.search(r'variable "nova_input_price_per_million_usd" \{[^}]*default\s+=\s+0\.33', variables)
    assert re.search(r'variable "nova_output_price_per_million_usd" \{[^}]*default\s+=\s+2\.75', variables)
    assert re.search(r'default\s+=\s+"aws-price-list/AmazonBedrock/us-east-1/\d{14}"', variables)
