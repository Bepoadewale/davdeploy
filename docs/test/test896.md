# test896 — Spend alerts in the deploy role's stack: one customer stack

Date: 2026-12-27

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `045506daadf20babb49bf70e03bc1ca74dbcc581` (merge of `feat/spend-in-deploy-role` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #896's verification report; the PR is the primary record.

## Resources created

- aws_s3_object.published_customer_templates["cloudformation/customer-nova-apply-role-80f003aa….yaml"] will be created

## Commands executed

- `pytest tests`: 3291 passed. `make lint`: passed. `make openapi-check`: matched.
- `validate-template`: the deploy role and connect templates are valid.
- Template host plan: 1 to add, 0 to change, 0 to destroy.
- Bootstrap: `aws_iam_policy.api_spend_alerts will be updated in-place`, then Apply complete: 0 added, 1 changed, 0 destroyed.

## Observed result

```
aws_s3_object.published_customer_templates["cloudformation/customer-nova-apply-role-80f003aa….yaml"] will be created
Plan: 1 to add, 0 to change, 0 to destroy.
```

## Teardown

- **Removed:** the separate spend role template, the connect template's Spend nesting (restored to its pre-#891 content), the `spend-alerts` access mode, and the spend template URL wiring. Published objects still referenced by stacks or links are retained.
- Template host plan: 1 to add, 0 to change, 0 to destroy.
- Bootstrap: `aws_iam_policy.api_spend_alerts will be updated in-place`, then Apply complete: 0 added, 1 changed, 0 destroyed.
- Plan: 1 to add, 0 to change, 0 to destroy.

## Final boundary

- The owner account's deploy role stack update and a live budget cycle through the deploy role. Both run after merge.
