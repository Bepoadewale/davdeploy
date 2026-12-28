# test841 — fix: planning again after a permission update starts a fresh plan request

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `770321d65d097876490f77c6dd4bb02ddf4544a7` (merge of `fix/replan-after-permission-bump` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #841's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `pytest -q`: 3055 passed.
- `make lint`: passed.
- `pyright`: 0 errors.

## Observed result

- CodeBuild `davdeploy-nova-plan-only:284d4fd0-…`: `Nova plan runner failed closed; failure_code=RUN_BINDING_INVALID`. This was the teardown re-plan after #840's deploy.

## Teardown

- CodeBuild `davdeploy-nova-plan-only:284d4fd0-…`: `Nova plan runner failed closed; failure_code=RUN_BINDING_INVALID`. This was the teardown re-plan after #840's deploy.
- The hosted teardown retry follows the deploy.

## Final boundary

- The hosted teardown retry follows the deploy.
