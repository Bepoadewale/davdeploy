# test845 — fix(nova): let an Express service pass the tenant task role

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `d2c45163c5ddc242c1bb5a56b580495e455cd702` (merge of `fix/express-task-role-pass` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #845's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 3065 passed.
- `make lint PY=.venv/bin/python`: exit 0. `.venv/bin/pyright`: 0 errors.

## Observed result

- CloudTrail, 2026-12-26 09:06–09:08Z: `ecs:CreateExpressGatewayService` AccessDenied. The message: not authorized to perform `iam:PassRole` on `role/davdeploy-96115da3c45423a4f448-tasks` because no identity-based policy allows it.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted re-run of the worker + cache deploy waits for the template publish after merge.
