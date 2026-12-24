# ticket741: compare the stored plan expiry as UTC when starting an exact-plan apply

PR: https://github.com/Bepoadewale/davdeploy/pull/741
Branch: `fix/apply-start-naive-expiry`

## Problem / goal

The first hosted exact-plan apply (artifact 94d46479, approved at gate 3) failed with a 500. The API log shows `service.py create_generated_plan_apply_run: TypeError: can't compare offset-naive and offset-aware datetimes`.

`artifact.expires_at` comes back from the database without a timezone. The review and broker paths already normalise it; the apply-start path did not.

## Current repo state

- `main` at `f19e739` (after #740).

## Research / references used

- The API CloudWatch traceback.
- The existing normalisations in `service.py` (review) and `runner_credentials.py` (broker).

## Work planned for the PR

- `as_aware_utc()` reads naive values as UTC, and the apply-start expiry check uses it.
- Add a test for the helper.

## Acceptance criteria

- [x] The helper test passes, and the full suite passes.
- [ ] PR-head CI passes.
- [ ] After deploy, the hosted apply request for artifact 94d46479 is accepted.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`, `make lint` and `pyright` pass.

## Evidence files produced

- `docs/tickets/ticket741.md`

## Boundaries

- The only behaviour change is that a valid unexpired artifact can start an apply.

## Follow-up work

- An end-to-end service test that creates an apply run against a database-backed artifact.
