# test892 — Retain the previous customer connect template

Date: 2026-12-27

Execution type: local tests and GitHub CI

Customer repository: none (a control-plane change)

Commit: `50eb884e6214ea32a4aa976aef726fed9e67025c` (merge of `fix/retain-connect-template` into `main`)

AWS account: none

AWS region: none

This report was written after the merge from PR #892's verification report; the PR is the primary record.

## Resources created

None. Tests and CI create no AWS resources.

## Commands executed

- `scripts/customer-aws-template-host.sh plan` from this branch: 2 to add (the new connect and spend-role templates), 0 to change, 0 to destroy.
- `terraform fmt -check`: passed.
- `pytest tests/test_customer_aws_connection_contract.py`: 11 passed.

## Observed result

```
aws_s3_object.published_customer_templates["cloudformation/customer-connect-7a7290fc….yaml"] will be created
aws_s3_object.published_customer_templates["cloudformation/customer-spend-role-2cd852a5….yaml"] will be created
Plan: 2 to add, 0 to change, 0 to destroy.
```

## Teardown

- Keeps the previous customer connect template object (`customer-connect-b835605a…`) published. Existing stacks and setup links reference it, and #891's template change would otherwise make the template host plan delete it. The retained-key validation now also accepts connect and spend-role keys.
- `scripts/customer-aws-template-host.sh plan` from this branch: 2 to add (the new connect and spend-role templates), 0 to change, 0 to destroy.
- Plan: 2 to add, 0 to change, 0 to destroy.

## Final boundary

None beyond the publish itself, which runs after merge.
