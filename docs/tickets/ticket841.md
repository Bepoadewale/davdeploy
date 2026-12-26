# ticket841: planning again after a permission update starts a fresh plan request

PR: https://github.com/Bepoadewale/davdeploy/pull/841
Branch: `fix/replan-after-permission-bump`

## Problem / goal
After a DavDeploy permission update (apply scope v15, role profile v18, plan read v1.11, plan role v7), "Plan again" on a plan from before the update re-queued the old request. That request still bound the older permission versions, so the runner refused it at once (`RUN_BINDING_INVALID`, "plan request targets a different apply permission scope"). The customer had no way forward from that plan. The hosted container + PostgreSQL teardown retry hit this after #840 deployed.

## Current repo state
- `replan_generated_plan_run` always requeues the same request.
- A new request (`POST …/generated-plan-runs`) binds the current versions and plans fine.

## Research / references used
- CodeBuild `davdeploy-nova-plan-only:284d4fd0-…`: `Nova plan runner failed closed; failure_code=RUN_BINDING_INVALID`.
- `nova_plan_codebuild._bound_permission_versions` refuses any bound version that is not current.

## Work planned for the PR
- When a request binds permission versions that are no longer current, planning again creates the same revision and mode as a new request, which binds the current versions. Its review, preflight and approval are its own. Other cases are unchanged.

## Acceptance criteria
- Planning again on a destroy plan bound to an older apply scope returns a fresh queued destroy request bound to the current versions.

## Acceptance status
Met in tests. The hosted teardown retry follows the deploy.

## Tests / validation performed
- `pytest -q`: 3055 passed, including `test_a_plan_bound_to_older_permissions_is_planned_again_as_a_fresh_request`.
- `make lint` and `pyright`: passed.

## Evidence files produced
None.

## Boundaries
- The fresh request counts against the revision's normal plan limits, not the re-plan limit.

## Follow-up work
- Retry the container + PostgreSQL teardown.
