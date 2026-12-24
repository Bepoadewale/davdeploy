# ticket766: bind the plan read scope and plan role profile versions into the plan request

PR: https://github.com/Bepoadewale/davdeploy/pull/766
Branch: `fix/plan-request-binds-plan-profile-versions`

## Problem / goal

After #764 (plan read v1.5, plan role profile v2), an identical plan request still returned the earlier plan run that had failed under v1.4. Its `request_sha256` did not include the plan role's versions. #759 binds the apply versions; the plan role's versions need the same treatment, so a new read scope or profile produces a fresh plan.

## Current repo state

- `main` after #765.

## Research / references used

- Hosted run log: `plan request 202 FAILED` immediately after the v1.5 deploy.

## Work planned for the PR

- The request document binds `plan_access_policy_version` and `plan_role_profile_version`. The runner refuses a request bound to other versions, like the apply fields.

## Acceptance criteria

- [x] Tests: the stored request carries both fields; the runner accepts the current versions and refuses others.
- [ ] PR-head CI passes.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,686 passed), `make lint` and `pyright`.

## Evidence files produced

- `docs/tickets/ticket766.md`

## Boundaries

- Plan request identity only.

## Follow-up work

- Fresh hosted plan under v1.5 with #765's pricing fix.
