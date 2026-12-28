# test824 — fix: a duplicate project name is a 409 conflict, not a 500

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `0f7abe998a735554ac958b53ea5e4dd38be40427` (merge of `fix/duplicate-project-name-409` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #824's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `pytest`: 2942 passed (new `test_a_duplicate_project_name_is_a_conflict_not_a_server_error`).
- `make lint` and `pyright`: pass.

## Observed result

```
2942 passed, 1 warning
```

## Teardown

No teardown recorded in the PR.

## Final boundary

None beyond the hosted API, which runs the same service code.
