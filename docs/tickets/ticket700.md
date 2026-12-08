# ticket700 — keep documented Nova limits in step with the code

PR: https://github.com/Bepoadewale/davdeploy/pull/700
Branch: `fix/nova-documented-limits`

## Problem / goal

`docs/architecture/nova-2-lite.md` said Terraform generation permits "at most two semantic attempts". PR #625 (2026-12-01) configured the hosted product service for five, the generator's cap, and the doc was not updated. Nothing checked the doc against the code. The hosted run corpus (PR #699) also shows that raising attempts has not recovered runs: none of 34 hosted runs produced a validated proposal, and every run since prompt v79 used all five attempts.

Goal: correct the doc, name the limits in code, add a test that fails when the doc and code disagree, and record that limits are raised only with hosted evidence.

## Current repo state

- `main` at `966c04b`. Limits were literals: `max_semantic_attempts=5` in `service.py`, `range(1, 6)` and `120` in `terraform_generation.py`, `range(2)` in `model_gateway.py`.

## Research / references used

- `docs/tickets/ticket625.md`, `tests/fixtures/nova_hosted_runs.json`, `scripts/nova_run_corpus.py --report`.

## Work planned for the PR

- Constants `MAX_SEMANTIC_ATTEMPTS`, `HOSTED_SEMANTIC_ATTEMPTS`, `DEFAULT_TOTAL_TIMEOUT_SECONDS` (terraform generation) and `JSON_REPAIR_ATTEMPTS` (gateway); the service and validation use them. Values unchanged.
- Correct the doc and add the evidence rule for raising limits.
- `tests/test_documented_limits.py`: semantic attempts, cap, deadline, JSON repairs, the configuration block's defaults and the Terraform intent-repair default.

## Acceptance criteria

- [x] The doc states the configured values.
- [x] The new test passes, and fails against `main`'s doc (checked).
- [x] No limit value changes; full suite passes.
- [ ] PR-head CI passes.

## Acceptance status

- Met: verified locally. Pending: PR-head CI.

## Tests / validation performed

- `.venv/bin/python -m pytest -q tests/test_documented_limits.py` — 4 passed; with `main`'s doc restored, the attempt test fails.
- `.venv/bin/python -m pytest -q` — full suite passed.
- `make lint`, `.venv/bin/pyright`, OpenAPI snapshot, corpus check — passed.

## Evidence files produced

- `docs/tickets/ticket700.md`

## Boundaries

No behaviour change.

## Follow-up work

- None.
