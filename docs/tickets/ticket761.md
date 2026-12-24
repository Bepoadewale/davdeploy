# ticket761: migrate the permission preflight table (schema version 37)

PR: https://github.com/Bepoadewale/davdeploy/pull/761
Branch: `fix/migrate-permission-preflight-table`

## Problem / goal

#758 added the `generated_plan_permission_preflights` model, but no migration step. Production was at schema version 36, so the deploy's migration run created nothing. After deploying #758, `GET /api/v1/generated-plan-artifacts/{id}` fails for plans that have a customer apply scope, because it reads the missing table. A Data API query confirms `relation "generated_plan_permission_preflights" does not exist`, and `hosted_gate4.py` got a non-JSON error body back.

## Current repo state

- `main` at `6ad2f2b` (after #760). Production schema is at version 36.

## Research / references used

- `db.run_migrations`: versioned steps, where fresh databases record the latest version.
- The `terraform-apply.yml` "Run and verify database migrations" step.

## Work planned for the PR

- Migration **37** creates the missing table through `create_all` (which only adds tables), using a small `_create_missing_tables` helper. Fresh databases record 37.
- An upgrade test from a version-36 database without the table.

## Acceptance criteria

- [x] The v36 → v37 test creates the table; the fresh-schema and upgrade tests expect 37.
- [ ] PR-head CI passes.
- [ ] After deploy, the table exists and the artifact view loads again.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,676 passed), `make lint` and `pyright`.

## Evidence files produced

- `docs/tickets/ticket761.md`

## Boundaries

- Additive only.

## Follow-up work

- None.
