# ticket745: retry an exact-plan apply whose build failed before customer credentials were issued

PR: https://github.com/Bepoadewale/davdeploy/pull/745
Branch: `feat/apply-retry-after-precredential-failure`

## Problem / goal

Apply run 46acbdf9 is `RECONCILIATION_REQUIRED` / `APPLY_BUILD_FAILED`. Its build failed 13 s in, and CloudTrail shows no AssumeRole into the customer role. The retry from #743 refuses runs that have a recorded build. Re-queueing the same runner ID would also adopt the old FAILED build.

## Current repo state

- `main` at `6a95047`. That is an empty bootstrap commit, pushed to `main` by mistake; it has no file changes. It sits on `dbed897` (#744).

## Research / references used

- `issue_nova_apply_credentials` commits a `nova_apply_credentials.issued` audit event before it returns credentials, and fails with 503 if it cannot record one.
- Every apply lookup (input, broker, state, reconcile) is keyed on `runner_run_id`. Plan-run retries already rotate it.

## Work planned for the PR

- `retry-dispatch` also accepts `APPLY_BUILD_FAILED` with a recorded build, when no `nova_apply_credentials.issued` event exists for the run.
- That case rotates `runner_run_id` and the CodeBuild idempotency token, and clears the build ID, ARN, result metadata and `started_at`.
- The update is conditional on the observed build ID, and the audit records the previous build and the rotation.

## Acceptance criteria

- [x] Test: a failed run with no issuance record is re-queued with a fresh runner ID and token and a cleared build; a run with an issuance record is refused.
- [ ] PR-head CI passes.
- [ ] After deploy, run 46acbdf9 dispatches a new build.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`, `make lint`, `pyright` and `make openapi-check` pass.

## Evidence files produced

- `docs/tickets/ticket745.md`

## Boundaries

- A run whose build ever received customer credentials is never retried this way; it still needs state reconciliation.

## Follow-up work

- None.
