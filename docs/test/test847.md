# test847 — fix(nova): accept what AWS reports back when re-planning a worker deploy

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `f148ec63d93a455ef139fc1b2cb739fba7dd1f2b` (merge of `fix/container-replan-known-values` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #847's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- Local replay of hosted plan run 68bc892c… with its input and the stored state. Before: `container_worker_role_invalid`, `container_worker_task_invalid`, `ssm_parameter_kms_key_invalid`, pricing INCOMPLETE. After: review findings only, pricing COMPLETE (5496–16124).
- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 3067 passed.
- `make lint` exit 0; `pyright` 0 errors.

## Observed result

- Hosted plan build: `Nova plan runner failed closed; failure_code=PLAN_POLICY_DENIED.`

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted re-run follows the deploy of this change.
