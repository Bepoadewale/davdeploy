# test840 — fix: hold a build's Terraform state lock as long as its state credential

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `ab012884f647d99844a67c71045d7e419b6d5962` (merge of `fix/state-lock-lifetime` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #840's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `pytest -q`: 3054 passed.
- `make lint`: passed.
- `pyright`: 0 errors.

## Observed result

- API Lambda at 2026-12-26T07:37:37Z: `terraform state write refused for ecba7818-…: state write requires this active build's Terraform lock`.
- CodeBuild `c6607d6d-…`: `Failed to save state` 22.5 minutes after start.

## Teardown

- Fixes the hosted container + PostgreSQL teardown: every resource was deleted, but the run ended in RECONCILIATION_REQUIRED. Deleting Aurora took about 22 minutes, and the Terraform state lock expired after 20. The final state write was refused (`state write requires this active build's Terraform lock`). A build's lock now lasts as long as its own state credential (an hour), never less than 20 minutes.
- The hosted teardown retry follows the deploy.

## Final boundary

- The hosted teardown retry follows the deploy.
