# test883 — Name the failing Terraform block in apply diagnostics

Date: 2026-12-27

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `3eb0c8f8b19e5342fee3d70ae090338f9b8e6b48` (merge of `feat/apply-diagnostics-address` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #883's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3247 passed.

## Observed result

- Apply bb74cf52: `"failure_diagnostics": null`. Teardown plan: `delete_count: 12`, then DESTROYED_VERIFIED.

## Teardown

- Apply bb74cf52: `"failure_diagnostics": null`. Teardown plan: `delete_count: 12`, then DESTROYED_VERIFIED.

## Final boundary

- The hosted rerun.
