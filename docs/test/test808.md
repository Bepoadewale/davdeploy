# test808 — chore: retain the v11 apply-role template for existing stacks

Date: 2026-12-25

Execution type: local tests and GitHub CI

Customer repository: none (a control-plane change)

Commit: `6bf6bf218623637060bc37e61530e953e69c2c8d` (merge of `chore/retain-apply-role-v11-template` into `main`)

AWS account: none

AWS region: none

This report was written after the merge from PR #808's verification report; the PR is the primary record.

## Resources created

None. Tests and CI create no AWS resources.

## Commands executed

- `scripts/customer-aws-template-host.sh plan`: `Plan: 1 to add, 0 to change, 0 to destroy.` (only the v12 key `281ccbea…` is created). Before this change, the plan was 1 to add and 1 to destroy (v11 `1db0469c…`).

## Observed result

```
# aws_s3_object.published_customer_templates["cloudformation/customer-nova-apply-role-281ccbea46df37b58fd81253e08fdd87dc2d69c9ec6f76935fac7d586b762b4f.yaml"] will be created
Plan: 1 to add, 0 to change, 0 to destroy.
```

## Teardown

- Keeps the v11 Nova apply-role template published when v12 (PR #807) is published. Without this, the template-host plan would destroy the v11 object that existing stacks reference.
- `scripts/customer-aws-template-host.sh plan`: `Plan: 1 to add, 0 to change, 0 to destroy.` (only the v12 key `281ccbea…` is created). Before this change, the plan was 1 to add and 1 to destroy (v11 `1db0469c…`).
- Plan: 1 to add, 0 to change, 0 to destroy.

## Final boundary

None beyond the apply, which follows this merge.
