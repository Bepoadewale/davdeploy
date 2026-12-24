# ticket733 — name the failed check when a Nova plan result cannot be reconciled

PR: https://github.com/Bepoadewale/davdeploy/pull/733
Branch: `fix/nova-plan-result-reconciliation-detail`

## Problem / goal

Hosted run 5bcdc0cf (fitness-backend, with customer usage ranges) produced a successful plan build (ad86d0c6). Its stored result shows policy `ELIGIBLE_FOR_HUMAN_REVIEW` with no findings, and pricing `COMPLETE` at $0.00–$13.40 a month, within budget.

The API still left the run in `RECONCILIATION_REQUIRED` / `PLAN_RESULT_RECONCILIATION_REQUIRED`, including after `reconcile-build`.

A local `read_result` with the production dispatcher succeeds. So one of about 25 database-bound checks in `_persist_verified_nova_plan_result` rejects the result, and the summary doesn't say which.

## Current repo state

- `main` at `45cca0e`.

## Research / references used

- `ProductService._persist_verified_nova_plan_result` and the reconciliation path.
- #727's safe-detail pattern.

## Work planned for the PR

- `_safe_plan_result_check` returns the failing check's fixed message only when all of these hold:
  - the exception is exactly a `ValueError`, `GeneratedPlanArtifactError` or `NovaPlanDispatchError` (no subclasses, so pydantic and JSON errors are excluded);
  - the message is safe text of up to 200 characters.
  
  Otherwise it returns `unclassified`. The run's `error_summary` appends `Failed check: …`.

## Acceptance criteria

- [x] Fixed messages are named. Parser, validation, provider and unsafe messages are not (new tests).
- [ ] PR-head CI passes; the hosted reconciliation names the check.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`, `make lint`, `pyright`: passed.

## Evidence files produced

- `docs/tickets/ticket733.md`

## Boundaries

- No change to which results are accepted.

## Follow-up work

- Fix the check that this names.
