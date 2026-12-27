# ticket895: read a project's latest deployment state from the database, not the session

PR: #895
Branch: fix/spend-target-fresh-state

## Problem / goal
After #894, the live end-to-end check had three steps:
- A limit set before the first deploy waited.
- The deploy's hook created the budget 0.3 s after the apply finished.
- At teardown the hook fired 0.3 s after DESTROYED_VERIFIED, but it re-synced the budget as deployed, so the budget stayed.

`_spend_target` selected the latest finished run as an ORM entity. SQL chose the teardown row, but the session (`expire_on_commit=False`) already held that run with the state it had before the reconcile's bulk update, BUILD_STARTED.

## Current repo state
#894 passes the final state into the hook, but `_spend_target` still read `run.state` from the identity map.

## Research / references used
SQLAlchemy: a query that returns an entity already in the identity map does not overwrite its loaded attributes, unless `populate_existing` is set.

## Work planned for the PR
`_spend_target` selects plain columns (`state`, `artifact_id`), which always come from the database.

## Acceptance criteria
After a verified teardown, the hook deletes the budget.

## Acceptance status
Met in a regression test that reproduces the stale session: it fails on the old code (`'DEPLOYED' == 'TORN_DOWN'`) and passes on the new. The live check follows the deploy.

## Tests / validation performed
- `pytest tests`: 3289 passed, including `test_the_budget_target_reads_the_state_a_bulk_update_just_wrote`.
- `make lint`: passed.

## Evidence files produced
None.

## Boundaries
No API or permission change.

## Follow-up work
None.
