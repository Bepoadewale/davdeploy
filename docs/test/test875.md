# test875 — Let the apply role check read the Kubernetes ceiling

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `6de9a6f309d47b970fcc271b0812d9386d49ba81` (merge of `fix/kubernetes-inspection` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #875's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3227 passed. `make lint` is clean.

## Observed result

- Hosted: `deploy preflight 200 UNVERIFIABLE dedicated customer apply Kubernetes policy is unavailable`. The policy exists (`aws iam get-policy`: version v1, 1 attachment).

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted preflight passing follows this PR's deploy.
