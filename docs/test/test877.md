# test877 — Let the cluster creator's admin access entry be created

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `100af251a6c10decab676bd5e1023e27f65c80a7` (merge of `fix/eks-access-entry` into `main`)

AWS account: `654654474502`

AWS region: `us-east-1`

This report was written after the merge from PR #877's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3227 passed. `make lint` is clean.

## Observed result

- Before: `not authorized to perform: eks:CreateAccessEntry on resource: arn:aws:eks:us-east-1:654654474502:cluster/davdeploy-c17534630b5dfcafebe9`.
- After: `InvalidParameterException: The subnet ID 'subnet-00000000000000001' does not exist`.

## Teardown

No teardown recorded in the PR.

## Final boundary

- Hosted cluster creation follows this PR's deploy and the stack update.
