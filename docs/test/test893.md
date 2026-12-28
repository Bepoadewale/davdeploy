# test893 — Move the spend alerts grant to a managed policy

Date: 2026-12-27

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `2d5f612a13a4498e39585196e305757c99ff28ed` (merge of `fix/spend-assume-managed-policy` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #893's verification report; the PR is the primary record.

## Resources created

- Operations bootstrap `terraform plan`: `aws_iam_policy.api_spend_alerts will be created`, Plan: 1 to add, 0 to change, 0 to destroy. Applied: 1 added.

## Commands executed

- `pytest tests`: 3286 passed. `make lint`: passed.
- Operations bootstrap `terraform plan`: `aws_iam_policy.api_spend_alerts will be created`, Plan: 1 to add, 0 to change, 0 to destroy. Applied: 1 added.

## Observed result

```
Error: putting IAM Role (davdeploy-api) Policy (control-plane-access): ... LimitExceeded: Maximum policy size of 10240 bytes exceeded for role davdeploy-api
aws_iam_policy.api_spend_alerts: Creation complete after 2s
```

## Teardown

- Operations bootstrap `terraform plan`: `aws_iam_policy.api_spend_alerts will be created`, Plan: 1 to add, 0 to change, 0 to destroy. Applied: 1 added.

## Final boundary

The control-plane apply with the attachment runs after merge.
