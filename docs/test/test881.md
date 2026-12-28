# test881 — Tell customers why an apply failed and what they can do

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `e9564ffb5ea5137575bac725a1777154becb7900` (merge of `feat/apply-failure-guidance` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #881's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3243 passed. `make lint` is clean, with complexity at baseline 92.

## Observed result

- Before: `DavDeploy terraform failure: EKS CreateCluster 403 AccessDeniedException` appeared only in CodeBuild; the run said "The apply did not complete successfully."

## Teardown

No teardown recorded in the PR.

## Final boundary

- No hosted failed apply has run since this change.
