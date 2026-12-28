# test836 — fix: plan a deploy again after its saved plan's apply failed

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `67d44875d86d56106a3dc7aa53a9c27c63dba9ac` (merge of `fix/replan-after-failed-apply` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #836's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `pytest -q`: 3003 passed. New tests cover deploy and destroy plans, running, uncertain and healthy applies, and a newer apply.
- `make lint`: passed.
- `pyright`: 0 errors.
- `openapi-check`: matches.

## Observed result

Hosted run 33450d89: `POST /replan` answered 409 "this plan still applies" after apply 67e2dd64 failed.

## Teardown

- `pytest -q`: 3003 passed. New tests cover deploy and destroy plans, running, uncertain and healthy applies, and a newer apply.

## Final boundary

The hosted re-plan follows this deploy.
