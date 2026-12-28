# test855 — chore: drop the v22 template key that was never published

Date: 2026-12-26

Execution type: local tests and GitHub CI

Customer repository: none (a control-plane change)

Commit: `82d94ae42253c9444f833a7d881bfbb060ec8a03` (merge of `chore/drop-empty-template-key` into `main`)

AWS account: none

AWS region: none

This report was written after the merge from PR #855's verification report; the PR is the primary record.

## Resources created

None. Tests and CI create no AWS resources.

## Commands executed

- `scripts/terraform-validate.sh`: valid.

## Observed result

- `customer-nova-apply-role-5583905f….yaml	0	2026-12-26T12:02:30+00:00`

## Teardown

- The template-host apply that deletes the object follows the merge.

## Final boundary

- The template-host apply that deletes the object follows the merge.
