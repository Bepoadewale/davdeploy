# ticket880: deploying again plans the account again

PR: #880
Branch: fix/replan-stale-plan-request

## Problem / goal

After a verified Kubernetes teardown, asking to deploy the same revision again
returned the earlier plan run: PLAN_READY_REVIEW_ONLY, already approved and
already applied. The request document is identical, so the plan request dedupes
to that run. The server knows the plan no longer applies
(`_replan_reason` = DEPLOYMENT_TORN_DOWN), but only an explicit `/replan`
call acted on it. The plan detail doesn't expose that reason, so a client can't
tell it has a stale plan.

## Current repo state

A FAILED plan is already planned again when it is requested again.

## Research / references used

- Hosted run 0a8905d3 came back for the redeploy after teardown b7cd2a65
  (DESTROYED_VERIFIED). Its apply c84f0d0a had finished before the teardown.

## Work planned for the PR

- A new request for a ready plan whose replan reason is set (torn down, expired,
  apply failed, no apply scope) plans it again under that request, the same way
  a FAILED plan is.

## Acceptance criteria

- While the deployment stands, the request returns the same ready plan. After a
  verified teardown, it queues a fresh plan with reason DEPLOYMENT_TORN_DOWN.

## Acceptance status

Met by `test_asking_to_deploy_again_after_a_teardown_plans_the_account_again`.

## Tests / validation performed

- `pytest` (3231 passed) and `make lint`.

## Evidence files produced

None.

## Boundaries

- A plan that still applies is returned unchanged. The re-plan limit still applies.

## Follow-up work

- Expose the replan reason in plan detail for clients.
