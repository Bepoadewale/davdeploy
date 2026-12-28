# test826 — feat: a plan whose result was refused can be planned again

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `3ebed1117fabdf7fa58fbc92ae8bbc6ac44986b5` (merge of `feat/replan-rejected-plan-result` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #826's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `pytest`: 2944 passed (new `test_a_plan_whose_result_was_refused_can_be_planned_again`).
- `make lint` and `pyright`: pass.

## Observed result

```
10 passed (tests/test_nova_lifecycle_updates.py)
```

## Teardown

No teardown recorded in the PR.

## Final boundary

The hosted re-plan of run bd0e1d40 runs after this deploys.
