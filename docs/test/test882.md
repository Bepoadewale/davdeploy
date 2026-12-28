# test882 — Refuse to deploy a stale customer connection template URL

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `9aef9333b249eaf39ecda405dbbc3480ece211f5` (merge of `fix/current-connection-template` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #882's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3244 passed.

## Observed result

- Verification job: `"state": "FAILED", "error": "role allow policy differs from the reviewed profile"`.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted plan on this commit.
