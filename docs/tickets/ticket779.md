# ticket779: a destroy plan binds the apply it reverses, so destroying again after a newer apply is a new request

PR: https://github.com/Bepoadewale/davdeploy/pull/779
Branch: `fix/destroy-binds-reversed-apply`

## Problem / goal

After the first certified teardown, a fresh create of the same revision reached `APPLIED_HEALTHY` (gates 4–5, apply run `e9296620…`). Requesting a destroy again returned the earlier destroy run and its artifact (8 deletes, already approved and applied): the destroy request was identified only by revision, mode and permission versions. The new workload could not be torn down without a new revision.

## Current repo state

- `main` after #778.

## Research / references used

- `request_generated_plan_run` reuses a run with the same request digest for the revision.

## Work planned for the PR

- A destroy request binds `destroys_apply_run_id`, the latest completed (`APPLIED_*`) apply of the revision. Repeating a destroy for the same apply still reuses its run; after a newer apply it is a new request.
- The runner accepts `destroys_apply_run_id` only alongside `plan_mode: destroy`, as a canonical UUID; a destroy without it is refused.

## Acceptance criteria

- [x] Service test: the destroy binds the latest apply; a repeat reuses the run; after a newer apply a new run binds that apply.
- [x] Runner test: valid destroy; refusal of the field on an apply, a destroy without it, a non-UUID and a non-canonical UUID.
- [ ] PR-head CI passes.
- [ ] Hosted teardown of the `APPLIED_HEALTHY` workload.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,729 passed), `make lint` and `pyright`.

## Evidence files produced

- `docs/tickets/ticket779.md`

## Boundaries

- Request identity only. Review, preflight, approval and apply are unchanged.

## Follow-up work

- Tear down the certification workload.
