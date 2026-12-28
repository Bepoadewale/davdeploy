# test894 — Remove a project's budget after teardown, and never re-arm its alerts

Date: 2026-12-27

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `af2382e029803dd114e8f44057c163d3bcc0cbfe` (merge of `fix/spend-sync-final-state` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #894's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `pytest tests`: 3288 passed. `make lint`: passed. `make openapi-check`: matched.

## Observed result

Live, before the fix: teardown `DESTROYED_VERIFIED` at 08:56Z, but the spend limit still read `"state": "ACTIVE"` with `synced_at` 08:49:59Z, and `describe-budget` still found the budget.

## Teardown

- 1. **The budget is now removed after teardown.** The owner-account test site tore down verified, but its budget stayed. The reconcile writes the final state with a bulk update, and sessions don't expire on commit, so the hook read the run as BUILD_STARTED and skipped it. The hook now takes the state it was just given. Reading the spend limit also re-syncs any budget not synced in ten minutes, as a safety net.
- 2. **Alerts are never re-armed.** A sync used to delete and recreate all five notifications, so AWS could re-send an alert it had already sent. Now only what differs changes: the budget is updated only when its limit or filter changed, and matching alerts are kept.
- Live, before the fix: teardown `DESTROYED_VERIFIED` at 08:56Z, but the spend limit still read `"state": "ACTIVE"` with `synced_at` 08:49:59Z, and `describe-budget` still found the budget.

## Final boundary

The removal of the leftover budget is checked live after deploy.
