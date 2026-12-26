# ticket871: A failed plan can be planned again

PR: #871
Branch: fix/retry-failed-plan

## Problem / goal

A hosted VM teardown plan failed on a plan-role read that #870 then fixed. It
could not be retried. A new teardown request matched the failed run's request
digest and returned that failed run, and replan refused anything but a ready
or refused plan. The customer had no way to tear the deployment down.

## Current repo state

`request_generated_plan_run` returned any earlier run with the same request
digest, whatever its state, and the database keeps one run per (revision,
request digest). `replan_generated_plan_run` accepted only
`PLAN_READY_REVIEW_ONLY` and refused results.

## Research / references used

- Hosted: POST destroy at 17:41 returned run 25e3daed (created 17:39, FAILED).
  Replan returned 409 "only a ready plan, or one whose result was refused,
  can be planned again".

## Work planned for the PR

- A FAILED plan is planned again like a refused result: the same run is
  requeued with a new runner attempt, reason `PLAN_FAILED`, within the replan
  limit, only for the current revision and only with no artifact.
- The same request after a failed plan does that too, so a retried teardown
  or deploy plans again instead of returning the failure.

## Acceptance criteria

- The same request after FAILED requeues the run with a new runner id.
  Replanning FAILED works. A run that has not failed is still returned as it
  is.

## Acceptance status

Met (unit test). The hosted VM teardown follows.

## Tests / validation performed

- `pytest` (3183 passed), with a regression test.
- `make lint`. The complexity ratchet holds, with the logic in
  `_existing_plan_request`.

## Evidence files produced

None.

## Boundaries

- Only plans, which only read the customer's account. Applies are unchanged.

## Follow-up work

- Hosted VM teardown.
