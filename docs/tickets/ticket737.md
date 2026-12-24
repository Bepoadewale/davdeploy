# ticket737: provision the Nova exact-plan apply runner within IAM limits and deploy-role grants

PR: https://github.com/Bepoadewale/davdeploy/pull/737
Branch: `fix/nova-exact-plan-apply-provisioning`

## Problem / goal

The first protected apply with the exact-plan apply runner enabled (run 51607172489, plan 51606870515) failed with two errors:
- `PutRolePolicy nova-exact-plan-apply-artifacts`: `LimitExceeded: Maximum policy size of 10240 bytes exceeded for role davdeploy-api`. The role's existing inline policies already total 8,648 bytes.
- `CreateLogGroup /aws/codebuild/davdeploy-nova-saved-plan-apply`: AccessDenied for `davdeploy-terraform-apply-github`.

## Current repo state

- `main` at `36248c1` (after #736).
- The apply runner's IAM role and its CodeBuild policy attachments were created. The log group, the project, the event rule and the routes were not.

## Research / references used

- The apply log.
- `aws iam get-role-policy` sizes for `davdeploy-api`.
- The `terraform-operations-bootstrap` statements `NovaPlanOnlyLogs` and `CodeBuildProjectLifecycle`.

## Work planned for the PR

- **Managed policy:** move the API's apply-artifacts policy into a bootstrap-owned managed policy `nova-exact-plan-apply-artifacts` (same statements). The control plane attaches it, as it does the other apply policies.
- **Deploy-role grants:** the deploy role now covers the apply runner's log group and its CodeBuild project lifecycle.
- **Test:** the infra test is updated to pin the managed policy.

## Acceptance criteria

- [x] The local bootstrap plan adds the managed policy and updates only the deploy-role policy: 1 add, 1 change, 0 destroy (executed).
- [x] `pytest -q` and `scripts/terraform-validate.sh` pass.
- [ ] PR-head CI passes.
- [ ] The bootstrap is applied, then the protected control-plane apply succeeds.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,621 passed).
- `make lint`.
- `scripts/terraform-validate.sh`.
- `terraform plan` on the bootstrap.

## Evidence files produced

- `docs/tickets/ticket737.md`

## Boundaries

- The policy statements are unchanged; only where the policy lives has changed.
- The deploy-role additions are limited to the exact runner names.

## Follow-up work

- Apply the bootstrap, then rerun the protected plan and apply.
