# test863 — fix(nova): prepare a virtual machine plan with its container image

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `fab6fa1f642d1ffc359cd819c79c6dcbe8c85371` (merge of `fix/vm-plan-preparation` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #863's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3158 passed. `make lint` is clean.

## Observed result

- Hosted: `deploy plan FAILED PREPARATION_REJECTED source artifact was supplied without a Lambda proposal`, after `ARTIFACT_READY` with a container image.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted VM deploy follows this deploy.
