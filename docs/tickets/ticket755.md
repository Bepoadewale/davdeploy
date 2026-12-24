# ticket755: probe the DynamoDB managed-key actions on an in-region key ARN

PR: https://github.com/Bepoadewale/davdeploy/pull/755
Branch: `fix/probe-dynamodb-key-on-a-key-arn`

## Problem / goal

After #754, the customer stack was updated (role profile v5). Verifying the live role against scope v6 failed: `kms:CreateGrant` and `kms:DescribeKey` on `*` were `explicitDeny`. The verifier probed the key actions on `"*"`, which the session's regional deny refuses. DynamoDB's real calls name the in-region `aws/dynamodb` key ARN, which the regional deny exempts.

## Current repo state

- `main` at `69c6401` (after #754). The template `120fae08…` is published, and the stack is `UPDATE_COMPLETE`.

## Research / references used

- Local `verify_nova_apply_role_profile` against the live role, with a simulation-result printer.

## Work planned for the PR

- Probe the key actions on `arn:aws:kms:<scope region>:<account>:key/<probe>` with `kms:ViaService = dynamodb.<region>.amazonaws.com`. The other `"*"` actions are still probed on `"*"`.

## Acceptance criteria

- [x] The probe test pins the key ARN, its actions and the via-service context.
- [x] Live verification with this branch: `VERIFIED nova-apply-plan-scope.v6 nova-apply-role-profile.v5 pairs 113`.
- [ ] PR-head CI passes.

## Acceptance status

- Met locally and live.

## Tests / validation performed

- `pytest -q` (2,646 passed), `make lint` and `pyright`.

## Evidence files produced

- `docs/tickets/ticket755.md`

## Boundaries

- Verifier only. No policy change.

## Follow-up work

- Deploy, then the hosted apply.
