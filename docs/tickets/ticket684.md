# ticket684 — add a complexity ratchet: no new or grown functions over McCabe 15

PR: https://github.com/Bepoadewale/davdeploy/pull/684
Branch: `quality/complexity-ratchet`

## Problem / goal

Ruff runs only its default rules, so function complexity is unchecked. Measured on `main` with ruff's McCabe rule (C901):

- 151 functions are over complexity 10, 87 over 15, 57 over 20, 24 over 30, 5 over 50 and 2 over 100.
- Highest: `evaluate_generated_plan_pricing` 242, `_check_vpc_topology` 102, `build_nova_plan_access_policy` 59, `_check_batch_fargate` 58, `pricing_evidence_is_approval_eligible` 54.

Making every existing function pass at once would be a rewrite. Goal: measure first, then stop complexity from growing, by enforcing a limit on new and changed code only.

## Current repo state

- `main` at `d2bbc89`. `pyproject.toml` sets `[tool.ruff.lint] ignore = ["B008"]` with default rule selection.
- Open PR #683 moves the runner credential routes and adds one `except` branch each to `issue_nova_plan_role_credentials` (21 to 22) and `issue_nova_apply_credentials` (16 to 17).

## Research / references used

- Local measurement: `ruff check apps/api/src scripts --select C901 --config 'lint.mccabe.max-complexity = N' --output-format json`.
- [Ruff C901 rule](https://docs.astral.sh/ruff/rules/complex-structure/).

## Work planned for the PR

- `scripts/check_complexity.py` runs ruff C901 at limit 15 and compares against `scripts/complexity_baseline.json`. It fails when a function not in the baseline exceeds 15, or a baselined function grows. Reductions are reported, and `--update` locks them in.
- Functions are keyed by name, not path, so moving code (as #683 does) needs no baseline change. When two functions share a name, the higher score is kept.
- The baseline holds the 86 function names currently over 15. It also includes the +1 from open PR #683, so either merge order passes.
- `make lint` runs the ratchet, so the CI `python` job and `make verify` enforce it.
- Unit tests for the comparison; `docs/QUALITY_GATES.md` updated.

## Acceptance criteria

- [x] Current complexity is measured and recorded in the baseline.
- [x] A new function over 15, or growth in a baselined function, fails `make lint`.
- [x] Moving a function between modules does not fail the ratchet.
- [x] Open PR #683 passes the ratchet in either merge order.
- [ ] PR-head CI passes.

## Acceptance status

- Met: measurement, ratchet, tests and docs, verified locally.
- Pending: PR-head CI.

## Tests / validation performed

- `.venv/bin/python scripts/check_complexity.py` — passed: 86 over 15, baseline 86; reports the two #683 allowances as headroom on `main`.
- `make lint PY=.venv/bin/python` — passed.
- `.venv/bin/python -m pytest -q tests/test_check_complexity.py` — 3 passed.
- Ratchet measured on the branches of PRs #680 to #683: only #683 raises two scores, both included.

## Evidence files produced

- `docs/tickets/ticket684.md`
- `scripts/complexity_baseline.json`

## Boundaries

Tooling only; no application behaviour change. The limit of 15 applies to app code and scripts, not tests.

## Follow-up work

- Lower the highest functions when they are next changed. `evaluate_generated_plan_pricing` (242) and `_check_vpc_topology` (102) are the clearest candidates.
- Consider lowering the limit to 10 once the baseline shrinks.
