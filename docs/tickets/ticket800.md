# ticket800: a destroy plan binds the newest apply that may have changed the account

PR: https://github.com/Bepoadewale/davdeploy/pull/800
Branch: `fix/destroy-binds-newest-credentialed-apply`

## Problem / goal

The hosted PostgreSQL history ran in this order:

1. The deploy, `APPLIED_UNHEALTHY`.
2. A teardown cut off by the old apply bound after deleting most resources. It had credentials and ended in `APPLY_BUILD_FAILED`.
3. A retry refused before credentials.

`_bind_plan_mode` considered only the newest run. Because that run had no credentials, it fell back to the deploy, and the identical destroy request reused the deploy's already-applied, now-stale 27-delete plan. The partial teardown, which actually changed the account, was skipped.

## Current repo state

`main` at `f19b492` (PR #799).

## Research / references used

- Destroy request: `destroys_apply_run_id` = the deploy, and the reused artifact said `ALREADY_APPROVED`.
- `service._bind_plan_mode` and `_apply_failed_before_customer_credentials`.

## Work planned for the PR

`_newest_reversible_apply_run` walks a plan's applies newest first. It returns the first that is `APPLIED_*`, or that failed after customer credentials were issued. Runs that never got credentials changed nothing, so they are passed over.

## Acceptance criteria

- [x] The hosted sequence binds the partial teardown.
- [x] The existing binding tests still pass.
- [x] The new test fails without the fix.
- [x] Suite, lint and pyright pass.

## Acceptance status

Met locally. The hosted destroy follows the deploy.

## Tests / validation performed

`pytest`: 2,769 passed.

## Evidence files produced

None.

## Boundaries

Destroy-plan binding only.

## Follow-up work

Finish the teardown, then the certification cycle.
