# ticket774: exact-plan apply accepts either id of a retried source plan and stages its objects under the runner id

PR: https://github.com/Bepoadewale/davdeploy/pull/774
Branch: `fix/apply-source-run-either-id`

## Problem / goal

#773 made new apply runs record the source plan's runner id, but the gate 6 destroy apply run had been recorded before it with the request id. Under #773 it would fail the runner authorization again. The run failed before customer credentials were issued, so retry-dispatch can safely re-queue it. Its request document is digest-bound, so it should be honoured, not hand-edited. A tenant id equal to the runner id would also have broken result validation, which expects the request document's value.

## Current repo state

- `main` after #773.

## Research / references used

- Result validation (`nova_apply_dispatch`) expects `source_plan_run_id` from the request document. The runner's staged-copy check compares `davdeploy-source-run-id`, which the staging step writes from the tenant value. Only the original approved objects carry the runner id, as `davdeploy-run-id`.

## Work planned for the PR

- Runner authorization: the artifact's `run_id` may be the source request's id or its runner id. The tenant's `source_plan_run_id` stays the apply run's recorded value, so results still match.
- Staging takes `source_object_run_id` (the artifact's `run_id`) for the original-object check. Staged copies still name the recorded source run.
- Worker binding: the recorded `source_plan_run_id` may be the resolved request's id or the artifact's `run_id`.

## Acceptance criteria

- [x] The state bootstrap test runs for a first attempt, a retried request and a retried request recorded before #773.
- [x] Staging test: objects under a runner id are refused without `source_object_run_id` and staged with it; the staged copy names the recorded source run.
- [ ] PR-head CI passes.
- [ ] Hosted gate 6 apply, through retry-dispatch.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,725 passed), `make lint` and `pyright`.

## Evidence files produced

- `docs/tickets/ticket774.md`

## Boundaries

- Identity binding only. Every value accepted names the same source request within the organization.

## Follow-up work

- Gate 6.
