# ticket792: a partial apply that ran with customer credentials can be torn down

PR: https://github.com/Bepoadewale/davdeploy/pull/792
Branch: `fix/teardown-after-partial-apply`

## Problem / goal

The first hosted PostgreSQL apply (run 4785f7e8) failed partway (`RECONCILIATION_REQUIRED`, `APPLY_BUILD_FAILED`). It left a VPC, a bucket, two queues, a role, a log group and an HTTP API in the customer account.

There was no way out:
- A new apply plan is denied, correctly, by `iam_secret_grant_role_must_be_new` and `isolated_aurora_network_not_new`, because those resources are no longer new.
- A destroy plan was refused with "a destroy plan needs an earlier completed apply of this plan".

## Current repo state

`main` at `04a0a32` (PR #791).

## Research / references used

- A local replay of the refused apply plan against the real partial state, which gave the two findings above.
- `retry_generated_plan_apply_dispatch` and its credential-issued audit record.

## Work planned for the PR

- A destroy plan also binds the newest apply when that apply failed after the broker issued customer credentials (`nova_apply_credentials.issued`), since it may have created resources.
- An apply that failed before credentials changed nothing, so it still cannot be "destroyed".

## Acceptance criteria

- [x] A destroy plan binds a credentialed partial apply.
- [x] A pre-credential failure still gets "earlier completed apply".
- [x] Suite, lint, pyright and the OpenAPI check pass.

## Acceptance status

All criteria met locally. The hosted teardown of the partial deployment follows the deploy.

## Tests / validation performed

- `test_destroy_plan_can_reverse_an_apply_that_failed_after_customer_credentials` (both cases).
- `pytest`: 2,762 passed.

## Evidence files produced

None.

## Boundaries

Destroy-plan binding only. The destroy plan is still judged by policy against the prior state, and still needs review, approval and the protected apply.

## Follow-up work

Hosted teardown of the partial deployment, then a fresh PostgreSQL apply.
