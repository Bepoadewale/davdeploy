# ticket826: a plan whose result was refused can be planned again

PR: https://github.com/Bepoadewale/davdeploy/pull/826
Branch: `feat/replan-rejected-plan-result`

## Problem / goal
Plan requests are idempotent: one run per revision and request document. A run whose finished
result the control plane refused (`PLAN_RESULT_RECONCILIATION_REQUIRED`) was a dead end.
Requesting the plan again returned the same refused run, even after the refusing check was fixed
(PR #825). The only way out was editing the revision. A customer could not recover alone.

## Current repo state
- `replan` accepts only `PLAN_READY_REVIEW_ONLY` runs, either expired or whose deployment was torn down.
- `retry` accepts only confirmed `FAILED` runs.

## Research / references used
Live: the static website plan bd0e1d40 stayed refused after PR #825 deployed.

## Work planned for the PR
`replan` also accepts a `RECONCILIATION_REQUIRED` run whose error is `PLAN_RESULT_RECONCILIATION_REQUIRED`, with reason `PLAN_RESULT_REJECTED`, when:
- the revision is current, and
- the run produced no artifact.

The plan build only reads the customer's account and its refused result was never approvable, so a new runner attempt is safe. Other uncertain states, where a build may still be running or input may be half written, stay excluded. The re-plan limit, idempotency and audit are unchanged.

## Acceptance criteria
- A refused result is requeued with a new runner id and the reason recorded.
- Build-start uncertainty is still refused.

## Acceptance status
Met.

## Tests / validation performed
- `test_a_plan_whose_result_was_refused_can_be_planned_again`.
- Full suite: 2944 passed.
- Lint and pyright.

## Evidence files produced
None.

## Boundaries
The frontend button comes in a separate PR in the frontend repository.

## Follow-up work
Frontend "Plan again" for refused results.
