# test837 — fix: update a deployed container whose database settings are known

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `23f57b56c20abbd81097f24152622311cbf6379c` (merge of `fix/container-database-update` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #837's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `pytest -q`: 3006 passed. New tests: the real update plan passes; a foreign host or secret is denied.
- `make lint`: passed.
- `pyright`: 0 errors.
- Update replay against the deployment's state: policy reviews only; pricing COMPLETE.

## Observed result

Hosted update plan 585f3216: `failure_code=PLAN_POLICY_DENIED` (`container_definition_invalid`).

## Teardown

No teardown recorded in the PR.

## Final boundary

The hosted update follows this deploy.
