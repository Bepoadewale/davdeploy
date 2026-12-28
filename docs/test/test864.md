# test864 — fix(nova): let role inspection read the virtual machine ceiling

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `319c6cb0b02de81e9be26e4635459c9dd6d2e5d2` (merge of `fix/vm-policy-inspection` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #864's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3159 passed. `make lint` is clean.

## Observed result

- Hosted preflight: `UNVERIFIABLE dedicated customer apply virtual machine policy is unavailable`.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted VM deploy follows this deploy.
