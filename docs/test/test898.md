# test898 — The deploy role's ceiling admits spend alerts

Date: 2026-12-27

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `8a56002a60a8440cd15ee4341d5ece8b6f21a99a` (merge of `fix/spend-ceiling` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #898's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `pytest tests`: 3293 passed, including a ceiling test that checks the four spend actions and that `iam:ListRoleTags` stays denied.
- `make lint`: passed. `make openapi-check`: matched. `validate-template`: valid.
- Template host plan: 1 to add, 0 to change, 0 to destroy.

## Observed result

```
simulate davdeployNovaApply-3964addb…: budgets:ModifyBudget explicitDeny, budgets:ViewBudget explicitDeny
simulate davdeploy-api sts:AssumeRole as davdeploy-spend-…: allowed
```

## Teardown

- Template host plan: 1 to add, 0 to change, 0 to destroy.

## Final boundary

- The live spend cycle, which runs after publish.
