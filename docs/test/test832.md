# test832 — chore: retain the role-profile v14 apply template

Date: 2026-12-26

Execution type: local tests and GitHub CI

Customer repository: none (a control-plane change)

Commit: `8e2763ca90c82bac137377e58c7c1eb149a92fbc` (merge of `chore/retain-apply-template-b91016e` into `main`)

AWS account: none

AWS region: none

This report was written after the merge from PR #832's verification report; the PR is the primary record.

## Resources created

None. Tests and CI create no AWS resources.

## Commands executed

- `scripts/customer-aws-template-host.sh plan` on 3bda925: refused with `Instance cannot be destroyed` for `customer-nova-apply-role-b91016e0….yaml`, which is the reason for this PR.
- `scripts/terraform-validate.sh`: valid.

## Observed result

`aws_s3_object.published_customer_templates["cloudformation/customer-nova-apply-role-b91016e0….yaml"] has lifecycle.prevent_destroy set`.

## Teardown

- Keeps the role-profile v14 Nova apply template published, so v15 (#831) can be published without destroying an object that existing stacks still reference.
- `scripts/customer-aws-template-host.sh plan` on 3bda925: refused with `Instance cannot be destroyed` for `customer-nova-apply-role-b91016e0….yaml`, which is the reason for this PR.
- `aws_s3_object.published_customer_templates["cloudformation/customer-nova-apply-role-b91016e0….yaml"] has lifecycle.prevent_destroy set`.

## Final boundary

The publish plan runs after merge.
