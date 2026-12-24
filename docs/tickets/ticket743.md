# ticket743: retry an exact-plan apply whose dispatch recorded no build

PR: https://github.com/Bepoadewale/davdeploy/pull/743
Branch: `feat/apply-run-dispatch-retry`

## Problem / goal

Apply run 46acbdf9 ended in `RECONCILIATION_REQUIRED` / `APPLY_BUILD_OUTCOME_UNCERTAIN` because of a missing IAM grant (fixed in #742). No build was ever started.

An artifact keeps a single apply run, and a new apply request returns that run. There was no way to re-dispatch it.

## Current repo state

- `main` at `bc723c7` (after #742).

## Research / references used

- `run_next_generated_plan_apply_run`: the worker calls `find_build_by_run_id` before `start_build`, so re-dispatching adopts any build that did start rather than duplicating it.

## Work planned for the PR

- `POST /api/v1/generated-plan-apply-runs/{id}/retry-dispatch` (administrator only, runner ready).
- It re-queues only a `RECONCILIATION_REQUIRED` run with error `APPLY_BUILD_OUTCOME_UNCERTAIN` or `APPLY_DISPATCH_LEASE_EXPIRED`, no recorded build ID, and an unexpired artifact.
- The update is conditional, audited, and wakes the worker.

## Acceptance criteria

- [x] Test: an operator is refused; an administrator re-queues and wakes the worker; a second retry, or a run with a recorded build, is refused.
- [ ] PR-head CI passes.
- [ ] After deploy, run 46acbdf9 dispatches a CodeBuild build.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`, `make lint` and `pyright` pass.

## Evidence files produced

- `docs/tickets/ticket743.md`

## Boundaries

- No new approval path. The run keeps its approved manifest, request digest and runner run ID, and the broker re-checks everything at apply time.

## Follow-up work

- A web UI control for this action.
