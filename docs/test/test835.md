# test835 — fix: create the container database without Aurora's refused public flag

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `7977de9a79bb639d5a3c1f1da2d653dcf83e7b70` (merge of `fix/aurora-cluster-public-flag` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #835's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `pytest -q`: 2997 passed.
- `make lint`: passed.
- `pyright`: 0 errors.
- Local plan replay (Terraform 1.14.7, AWS provider 6.75.0): policy reviews only; pricing COMPLETE; apply scope `nova-apply-plan-scope.v13`.

## Observed result

Apply build for run 67e2dd64: `DavDeploy terraform failure: RDS CreateDBCluster 400 InvalidParameterCombination`.

## Teardown

No teardown recorded in the PR.

## Final boundary

The hosted re-plan and apply follow this deploy.
