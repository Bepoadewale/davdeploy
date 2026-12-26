# ticket828: name each deployment's final database snapshot by its plan run

PR: https://github.com/Bepoadewale/davdeploy/pull/828
Branch: `fix/unique-final-snapshot`

## Problem / goal
The PostgreSQL blueprint names its Aurora final snapshot `<name>-final-<revision token>`. When a customer tears a deployment down, then deploys the same approved revision again, the new cluster carries the same final snapshot name as the one the first teardown kept. Teardown preparation then correctly refuses ("a final snapshot from an earlier teardown already exists"), so the second deployment can never be torn down without operator help. This happened live: a redeploy of an approved revision was APPLIED_HEALTHY, and its teardown failed with APPLY_BUILD_FAILED ("blueprint teardown could not be prepared").

## Current repo state
`nova_blueprints._revision_token(context.revision_id)` names the snapshot. `BlueprintContext` has no per-deployment identity.

## Research / references used
- The live teardown build `davdeploy-nova-saved-plan-apply:7acdf47c-…` log, and the customer account's manual cluster snapshots: `-final`, `-final-9ca4b6dfb079` and `-final-58e6a5e4771d`, the last kept by an earlier teardown of the same revision.
- `nova_teardown.prepare_blueprint_teardown`, which refuses an existing final snapshot.
- The apply scope allows `cluster-snapshot` actions by name prefix, and the plan policy treats `final_snapshot_identifier` as a metadata-only update, so renaming it in an update is already permitted.

## Work planned for the PR
- Add `BlueprintContext.plan_run_id`, which the service sets to the generated plan run compiling the proposal.
- Name the final snapshot `<name>-final-<sha256(revision:plan run)[:12]>`. Without a plan run (fixtures), keep the revision-only token.

## Acceptance criteria
- The same plan run compiles the same snapshot name. Different plan runs of the same revision compile different names.
- The service passes the run's own ID into the blueprint context.
- No change to the teardown's refusal of an existing snapshot, or to the apply scope.

## Acceptance status
Met in tests. A hosted redeploy and teardown of the PostgreSQL blueprint follows this deploy.

## Tests / validation performed
- `pytest -q`: 2954 passed.
- `make lint` passed (complexity ratchet).
- `pyright`: 0 errors.
- New assertions in `tests/test_nova_blueprints.py` and `tests/test_nova_plan_runs.py`.

## Evidence files produced
None beyond the tests.

## Boundaries
- Existing deployments keep their current snapshot name until their next update plan, which renames it in place.
- A deployment already stuck this way needs its own recovery: an update plan under the new naming, then teardown.

## Follow-up work
Recover the stuck hosted PostgreSQL deployment through an update plan, then a verified teardown.
