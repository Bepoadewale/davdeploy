# ticket773: an apply run binds the source plan's runner id, so plans from a retried request can be applied

PR: https://github.com/Bepoadewale/davdeploy/pull/773
Branch: `fix/apply-binds-source-runner-run-id`

## Problem / goal

#772 let the apply request find the plan request behind an artifact from a retried request. The apply build then failed at its first call with `403 Approved exact-plan apply authorization is no longer valid`, before Terraform ran, so nothing in AWS changed. The runner's authorization compared `artifact.run_id` (the runner id) with the request id. The stored plan and workspace objects also carry the runner id in `davdeploy-run-id` (checked live), while the apply staged them against `source_plan_run_id`, which was the request id.

## Current repo state

- `main` after #772.

## Research / references used

- Live: request `6cc938ae…`, runner id `36dc7050…`. The artifact `run_id` and both stored objects' `davdeploy-run-id` are `36dc7050…`.
- State credentials record the request id as `run_id`. The later check that the authorized source run is the credential's run covers that binding.

## Work planned for the PR

- An apply run's `source_plan_run_id` is the artifact's `run_id`: the source plan's runner id, which equals the request id on a first attempt, so existing apply runs are unchanged.
- The runner authorization resolves the request by id or runner id, within the organization, and binds the artifact, request document, staging request and audit to `source_plan_run_id`.
- The worker's check compares `artifact.run_id` with `source_plan_run_id` again.
- The state-credential check no longer compares the request id with `source_plan_run_id`; `self_run.id == run.id` already binds it.

## Acceptance criteria

- [x] The exact-plan state bootstrap test runs for a first-attempt and a retried request. The retried variant fails without the fix.
- [ ] PR-head CI passes.
- [ ] Hosted gate 6 apply.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,723 passed), `make lint` and `pyright`.

## Evidence files produced

- `docs/tickets/ticket773.md`

## Boundaries

- Identity binding only. Approval, manifest, pricing and revision checks are unchanged.

## Follow-up work

- Hosted gate 6.
