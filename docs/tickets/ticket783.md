# ticket783: an apply run records its plan's runner id, so retried and re-planned plans can be applied

PR: https://github.com/Bepoadewale/davdeploy/pull/783
Branch: `fix/apply-after-replan`

## Problem / goal

During the hosted certification of PR #781, a re-planned deploy was planned
(20 to create), preflighted and approved, but `POST .../apply` returned
**500**. No apply run was created, so nothing reached AWS.

`generated_plan_apply_runs.source_plan_run_id` is a foreign key to
`generated_plan_runs.id`, but the apply run stores `artifact.run_id`: the
runner id that names the saved plan. That is the request id only on a
request's first attempt. After an explicit retry (`retry_generated_plan_run`) or a re-plan
(#781), it is a new runner id, so PostgreSQL rejects the insert. SQLite tests
do not enforce foreign keys, so nothing caught it. Any retried plan could
never have been applied.

## Current repo state

`main` at `6c8b15c` (PR #782).

## Research / references used

- Every reader already treats the column as a runner id. `runner_credentials`
  resolves it by request id or runner id. The apply contract, workspace and
  artifact checks compare it with the saved plan's `davdeploy-source-run-id`
  metadata, which is the runner id. `_apply_source_runs` (#780) looks it up
  both ways.

## Work planned for the PR

- The model column is a plain `String(36)` with an index, not a foreign key.
- Migration 38 drops the single-column foreign key on that column, found by
  its catalog entry rather than by name (PostgreSQL only; SQLite tables come
  from the models). Fresh databases record version 38.

## Acceptance criteria

- [x] The column has no foreign key in the model.
- [x] On real PostgreSQL, a database in the deployed shape (version 37 with
      the foreign key) migrates to 38 without it; re-running is a no-op;
      a fresh database is created at 38 without it.
- [x] Suite, lint (complexity ratchet), pyright and OpenAPI pass.

## Acceptance status

All criteria met; the hosted apply is re-run after deploy.

## Tests / validation performed

- `test_an_apply_run_can_record_a_retried_or_replanned_runner_id`.
- Migration version expectations updated to 38.
- PostgreSQL 16 (embedded `pgserver`, local): fresh → 38 with no FK;
  re-created deployed shape with
  `generated_plan_apply_runs_source_plan_run_id_fkey` → migrated to 38, FK
  gone; idempotent re-run.
- `pytest`: 2741 passed; `make lint`, `pyright`, `make openapi-check` pass.

## Evidence files produced

None.

## Boundaries

Schema change only: one foreign key is dropped, and no data changes.
Approvals, manifests and the saved-plan binding are unchanged.

## Follow-up work

Re-run the hosted redeploy, update and teardown certification.
