# test895 — Read a project's latest deployment state from the database, not the session

Date: 2026-12-27

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `fd6919e7ae1a1ae67d76ebe89c8481cfc3c4e4d1` (merge of `fix/spend-target-fresh-state` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #895's verification report; the PR is the primary record.

## Resources created

- New regression test `test_the_budget_target_reads_the_state_a_bulk_update_just_wrote`. It loads the run in the session, bulk-updates it the way the reconcile does, then asks for the target. On the old code it fails with `assert 'DEPLOYED' == 'TORN_DOWN'`; it passes with the fix.

## Commands executed

- New regression test `test_the_budget_target_reads_the_state_a_bulk_update_just_wrote`. It loads the run in the session, bulk-updates it the way the reconcile does, then asks for the target. On the old code it fails with `assert 'DEPLOYED' == 'TORN_DOWN'`; it passes with the fix.
- `pytest tests`: 3289 passed. `make lint`: passed.

## Observed result

```
teardown final "state": "DESTROYED_VERIFIED", "finished_at": "2026-12-27T09:23:50.581000"
spend limit "state": "ACTIVE", "synced_at": "2026-12-27T09:23:50.901000+00:00"
describe-budget: BudgetName (still present)
```

## Teardown

- The live check after #894 showed the hook firing at teardown, 0.3 s after DESTROYED_VERIFIED, yet re-syncing the budget as *deployed*. `_spend_target` selected the latest finished run as an ORM entity. SQL picked the teardown row, but the session (`expire_on_commit=False`) already held that run as BUILD_STARTED, from before the reconcile's bulk update, and SQLAlchemy does not overwrite loaded attributes. It now selects plain columns.
- teardown final "state": "DESTROYED_VERIFIED", "finished_at": "2026-12-27T09:23:50.581000"
- The live teardown removal is rechecked after deploy.

## Final boundary

The live teardown removal is rechecked after deploy.
