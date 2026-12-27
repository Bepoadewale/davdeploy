# ticket894: remove a project's budget after teardown, and never re-arm its alerts

PR: #894
Branch: fix/spend-sync-final-state

## Problem / goal
In the live check of #891, a verified teardown of the owner account's test site did not delete the project's AWS Budget, and no warning was logged. The reconcile saves the final state with a bulk `UPDATE` (`synchronize_session=False`), and sessions use `expire_on_commit=False`. The hook's `db.get` therefore saw the run as BUILD_STARTED and skipped it.

Also, every sync deleted and recreated all five notifications. Repeating it could make AWS re-send an alert it had already sent.

## Current repo state
`sync_spend_limit_after_apply(run_id)` read the run's state from the session. `spend_limit_detail` re-synced only failed or waiting budgets.

## Research / references used
- `db.py`: `sessionmaker(..., expire_on_commit=False)`.
- AWS Budgets notifications: `DescribeSubscribersForNotification`.

## Work planned for the PR
- The hook takes the final state the reconcile just wrote.
- `sync_budget` changes only what differs:
  - it updates the budget only when its limit, filter or period changed;
  - it keeps any alert whose type, threshold and subscribers already match.
- Reading the spend limit re-syncs any budget not synced in the last ten minutes. This also catches a missed teardown.

## Acceptance criteria
- After a verified teardown, the budget is deleted and the limit reads REMOVED.
- A repeated sync makes no AWS changes.

## Acceptance status
Met in unit tests. Live: the leftover budget from the live check is removed on the next read after deploy.

## Tests / validation performed
- `pytest tests`: 3288 passed, including:
  - `test_repeating_a_sync_changes_nothing_so_aws_never_resends_an_alert`;
  - `test_the_hook_acts_on_the_final_state_even_when_the_sessions_copy_is_stale`.
- `make lint`: passed. `make openapi-check`: matched.

## Evidence files produced
None.

## Boundaries
No API or permission change.

## Follow-up work
None.
