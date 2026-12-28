# test810 — chore: retain the rejected v12 apply-role template key

Date: 2026-12-25

Execution type: local tests and GitHub CI

Customer repository: none (a control-plane change)

Commit: `c49fbc550f7b2139827d0355ab0c7f7c3602e78c` (merge of `chore/retain-rejected-v12-template` into `main`)

AWS account: none

AWS region: none

This report was written after the merge from PR #810's verification report; the PR is the primary record.

## Resources created

None. Tests and CI create no AWS resources.

## Commands executed

- `scripts/customer-aws-template-host.sh plan`: `Plan: 1 to add, 0 to change, 0 to destroy.` (corrected key `d63e24c4…` only). Before this change: `Error: Instance cannot be destroyed`.

## Observed result

```
  # aws_s3_object.published_customer_templates["cloudformation/customer-nova-apply-role-d63e24c4a61a09d63649f4d6427e08be2575a2e88cf81daae20103f7210e83c8.yaml"] will be created
Plan: 1 to add, 0 to change, 0 to destroy.
```

## Teardown

- Keeps the rejected first v12 template object (`281ccbea…`) published. Published keys are immutable and `prevent_destroy` refuses removing them, so without this the corrected template (PR #809) cannot be published.
- `scripts/customer-aws-template-host.sh plan`: `Plan: 1 to add, 0 to change, 0 to destroy.` (corrected key `d63e24c4…` only). Before this change: `Error: Instance cannot be destroyed`.
- Plan: 1 to add, 0 to change, 0 to destroy.

## Final boundary

None beyond the apply, which follows this merge.
