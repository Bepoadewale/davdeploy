# ticket840: hold a build's Terraform state lock as long as its state credential

PR: https://github.com/Bepoadewale/davdeploy/pull/840
Branch: `fix/state-lock-lifetime`

## Problem / goal
The hosted container + PostgreSQL teardown deleted every resource but ended in RECONCILIATION_REQUIRED. Terraform's final state write was refused with "state write requires this active build's Terraform lock": the HTTP state lock expires 20 minutes after it is taken, and deleting the Aurora writer and cluster (with the final snapshot) took about 22. The resources were gone, but the state still recorded them.

## Current repo state
- `POST /api/v1/terraform-state/{id}/lock` set every lock to expire after 20 minutes.
- The build's state credential and its customer session last an hour, and the apply timeout is 45 minutes.

## Research / references used
- API Gateway access log: two `POST /api/v1/terraform-state/ecba7818-…` requests returned 409 at 07:37:37Z.
- API Lambda log: `terraform state write refused … state write requires this active build's Terraform lock`.
- CodeBuild `davdeploy-nova-saved-plan-apply:c6607d6d-…`: started 07:15:06Z; failed 07:37:39Z with `Failed to save state`.

## Work planned for the PR
- A lock now lasts as long as the build's own state credential (at least 20 minutes). The lock is still bound to that run and build, and expired-lock reclaim still needs the build to be terminal.

## Acceptance criteria
- An apply whose state credential lasts an hour keeps its lock for that hour.

## Acceptance status
Met in tests. The hosted retry of the teardown follows the deploy.

## Tests / validation performed
- `pytest -q`: 3054 passed, including `test_a_builds_lock_lasts_as_long_as_its_state_credential`.
- `make lint` and `pyright`: passed.

## Evidence files produced
None.

## Boundaries
- A build that crashes holding its lock now blocks the state for up to an hour, not 20 minutes, unless reclaim finds the build terminal.

## Follow-up work
- Retry the container + PostgreSQL teardown with a fresh plan. It should refresh away the deleted resources and verify the retained final snapshot.
