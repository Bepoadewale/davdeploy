# ticket742: let the API look up existing exact-plan apply builds

PR: https://github.com/Bepoadewale/davdeploy/pull/742
Branch: `fix/api-list-apply-builds`

## Problem / goal

The first hosted exact-plan apply run (46acbdf9) went straight to `RECONCILIATION_REQUIRED` / `APPLY_BUILD_OUTCOME_UNCERTAIN`, and no CodeBuild build was started.

The dispatcher calls `ListBuildsForProject` to find an existing build for the run ID before `StartBuild`. `iam simulate-principal-policy` for `davdeploy-api` on `project/davdeploy-nova-saved-plan-apply` returns `ListBuildsForProject implicitDeny`, while the plan-only project is allowed.

## Current repo state

- `main` at `82f790c` (after #741).

## Research / references used

- IAM simulation of the API role on both runner projects.
- `NovaExactPlanApplyDispatcher.find_build_by_run_id`.

## Work planned for the PR

- The API recovery statement (`ListBuildsForProject`, `BatchGetBuilds`) also covers the apply project when the runner is enabled. `StartBuild` stays in its separate run-ID-conditioned policy.
- The tests are updated, and the alignment-sensitive assertion is made whitespace-tolerant.

## Acceptance criteria

- [x] `pytest -q` and `scripts/terraform-validate.sh` pass.
- [ ] PR-head CI passes.
- [ ] After deploy, a retried apply run starts a CodeBuild build.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`.
- `scripts/terraform-validate.sh`.
- IAM simulation, before the change.

## Evidence files produced

- `docs/tickets/ticket742.md`

## Boundaries

- Read-only CodeBuild lookups only.

## Follow-up work

- Surface the internal dispatch phase to operators. The customer view shows only a generic summary, which hid this cause.
