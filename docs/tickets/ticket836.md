# ticket836: plan a deploy again after its saved plan's apply failed

PR: https://github.com/Bepoadewale/davdeploy/pull/836
Branch: `fix/replan-after-failed-apply`

## Problem / goal
A saved plan applies once. When its apply build fails (`RECONCILIATION_REQUIRED` / `APPLY_BUILD_FAILED`), the request still points at that plan. Requesting a plan again returns the same run, because the request digest is unchanged. Re-planning refused with "this plan still applies", so a customer could not continue after a fixed failure without operator help.

## Current repo state
`_replan_reason` returns only `PLAN_EXPIRED` and `DEPLOYMENT_TORN_DOWN`.

## Research / references used
Hosted container-postgres run 33450d89: its apply 67e2dd64 failed (`RDS CreateDBCluster 400`, fixed in #835). Then `POST /replan` answered 409.

## Work planned for the PR
Add the reason `APPLY_FAILED`. It is returned when this plan's own apply finished as `RECONCILIATION_REQUIRED` or `FAILED` with `APPLY_BUILD_FAILED`, and that apply is still the newest apply of the revision. The fresh plan reads the current state and needs its own review, preflight and approval.

## Acceptance criteria
- A failed apply, for a deploy or a teardown plan, unlocks a re-plan and records the reason.
- A running, healthy or uncertain-outcome apply does not unlock one.
- An apply newer than the failed one keeps the plan locked.

## Acceptance status
Met in tests.

## Tests / validation performed
- `pytest -q`: 3003 passed.
- `make lint`, `pyright` and `openapi-check`: passed.

## Evidence files produced
None.

## Boundaries
- Uncertain outcomes still go through retry-dispatch or reconciliation.
- The frontend's re-plan button is a separate PR.

## Follow-up work
Offer re-plan in the frontend after a failed apply.
