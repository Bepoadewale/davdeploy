# ticket729 — keep the Lambda environment under its size cap

PR: https://github.com/Bepoadewale/davdeploy/pull/729
Branch: `fix/lambda-env-headroom-state-owner`

## Problem / goal

After #728, `NOVA_TERRAFORM_STATE_API_URL` moved to the API Gateway endpoint, which is 28 bytes longer than the edge domain. The protected plan (run 51584887376) then failed with `terraform_plan_unknown_failure` on `aws_lambda_function`.

The cause is the `runtime_environment_size_bytes <= 4000` precondition. The deployed environment measures 3,981 bytes as compact JSON, so the new URL puts it at about 4,009.

## Current repo state

- `main` at `7c7135e`.

## Research / references used

- `local.runtime_environment` and its preconditions in `main.tf`.
- The deployed Lambda environment, measured by variable name and size only.

## Work planned for the PR

- Remove `DAVDEPLOY_TERRAFORM_STATE_BUCKET_OWNER`. It always held the control-plane account ID, the same value as `DAVDEPLOY_NOVA_PLAN_BUCKET_OWNER`, which is set unconditionally.
- State storage now reads `DAVDEPLOY_NOVA_PLAN_BUCKET_OWNER`. This saves about 70 bytes.

## Acceptance criteria

- [x] No remaining references to the removed variable (`git grep`).
- [ ] PR-head CI passes.
- [ ] The protected plan passes its precondition, and the apply deploys.

## Acceptance status

- Met: verified locally. Pending: CI and the deploy.

## Tests / validation performed

- `pytest -q`, `make lint`, `pyright` and `terraform fmt -check` — all passed.

## Evidence files produced

- `docs/tickets/ticket729.md`

## Boundaries

- The expected bucket owner is still verified against the same account.

## Follow-up work

- The environment is close to its cap. Moving rarely changed ARNs into SSM would give lasting headroom.
