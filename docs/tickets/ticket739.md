# ticket739: load static control-plane settings from an SSM runtime config parameter

PR: https://github.com/Bepoadewale/davdeploy/pull/739
Branch: `feat/lambda-runtime-config-parameter`

## Problem / goal

With the Nova exact-plan apply runner enabled, the protected plan (run 51613150602) failed on `aws_lambda_function`.

The API and worker environment is 3,953 bytes live. The apply-runner and apply-role onboarding settings add about 800 bytes, which passes both the `runtime_environment_size_bytes <= 4000` precondition and Lambda's 4 KB limit.

Trimming derivable values saves under 600 bytes, so the limit would be hit again by the next feature.

## Current repo state

- `main` at `d41373b` (after #738).

## Research / references used

- `aws lambda get-function-configuration`: per-variable sizes (names and value lengths only).
- Duplicate-value check: only the two frontend-origin variables share a value.

## Work planned for the PR

- **Parameter:** `aws_ssm_parameter.runtime_config` (`/davdeploy/runtime-config`, String, Standard tier, ≤ 4 KB precondition). It holds the connection template URL, the exact-plan apply settings and the apply-role onboarding settings.
- **Environment:** the Lambda environment carries only `DAVDEPLOY_RUNTIME_CONFIG_PARAMETER` in their place.
- **Loader:** `davdeploy.runtime_config.load_runtime_config` runs first in the API and worker entry points.
  - It fills only `DAVDEPLOY_*` names that are not already set.
  - It raises on any read or shape error, so a cold start fails rather than running half-configured.
- **API role:** `ssm:GetParameter` on that one parameter.
- **Deploy role:** a new managed policy (`davdeploy-terraform-apply-runtime-config`) for that one parameter. Managed policies do not count toward the role's 10,240-byte inline cap.

## Acceptance criteria

- [x] Loader tests pass: no parameter; fill and precedence; unreadable and malformed values (executed).
- [x] The local bootstrap plan adds only the managed policy and its attachment: 2 add, 0 change, 0 destroy (executed).
- [x] `pytest -q`, `make lint`, `pyright` and `scripts/terraform-validate.sh` pass.
- [ ] PR-head CI passes.
- [ ] After the bootstrap apply, the protected plan succeeds with the apply flags on, and the apply succeeds.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,629 passed).
- `make lint`.
- `pyright`.
- `scripts/terraform-validate.sh`.
- Bootstrap `terraform plan`.

## Evidence files produced

- `docs/tickets/ticket739.md`

## Boundaries

- Only non-secret values move. Secrets stay in Secrets Manager and SSM SecureString parameters.

## Follow-up work

- Move more static settings into the parameter as features land.
