# ticket738: fit the deploy role's Nova runner grants under IAM's inline policy cap

PR: https://github.com/Bepoadewale/davdeploy/pull/738
Branch: `fix/deploy-role-nova-runner-grants`

## Problem / goal

Applying the bootstrap from #737 failed with `LimitExceeded: Maximum policy size of 10240 bytes exceeded for role davdeploy-terraform-apply-github`.

The role's inline policies total 10,006 bytes, and the four exact runner log-group ARNs plus a project ARN pushed it over the limit.

## Current repo state

- `main` at `b3cbb4e` (after #737).
- The managed policy `nova-exact-plan-apply-artifacts` was created. The deploy-role update was rejected.

## Research / references used

- `aws iam get-role-policy` sizes:
  - `davdeploy-serverless-control-plane`: 7,366 bytes
  - `davdeploy-terraform-apply-backend`: 2,470 bytes
  - `invoke-davdeploy-release-migrations`: 170 bytes

## Work planned for the PR

- `NovaPlanOnlyLogs` uses one ARN, `log-group:/aws/codebuild/davdeploy-nova-*`. It covers both runners and their `:*` stream ARNs.
- `CodeBuildProjectLifecycle` uses `project/davdeploy-nova-*`.
- Tests are updated.

## Acceptance criteria

- [x] The local bootstrap plan changes only the deploy-role policy, and its new size is 7,258 bytes, below the current 7,366 (executed).
- [x] `pytest -q` and `scripts/terraform-validate.sh` pass.
- [ ] PR-head CI passes.
- [ ] The bootstrap applies, then the protected control-plane apply succeeds.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`.
- `scripts/terraform-validate.sh`.
- `terraform plan` on the bootstrap.

## Evidence files produced

- `docs/tickets/ticket738.md`

## Boundaries

- The patterns stay inside DavDeploy's own `davdeploy-nova-*` CodeBuild names in this account and region.

## Follow-up work

- Move the deploy role's large inline policy to managed policies before it grows again.
