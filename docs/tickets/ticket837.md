# ticket837: update a deployed container whose database settings are known

PR: https://github.com/Bepoadewale/davdeploy/pull/837
Branch: `fix/container-database-update`

## Problem / goal
The first update of the hosted `container-postgres-v1` deployment (a new image digest) failed with `PLAN_POLICY_DENIED`. The container check expected `DATABASE_HOST` and `DATABASE_SECRET` to be unknown, as they are when the cluster is new. Once the cluster exists, Terraform plans their known values.

## Current repo state
`Checker.container` compares the planned environment with a shape that has no host value and no secret `value_from`.

## Research / references used
- Hosted run 585f3216 failed with `PLAN_POLICY_DENIED`.
- A local replay against the deployment's own state (Terraform 1.14.7, provider 6.75.0) reproduced `container_definition_invalid`.

## Work planned for the PR
Add `_database_settings_match`. The host and secret may be unknown, or equal to this plan's own cluster `endpoint` and `master_user_secret[0].secret_arn`. The rest of the environment is unchanged, and the reference proof still applies.

## Acceptance criteria
- The real update plan passes with reviews only.
- A host or secret that is not the plan's own cluster's is denied.

## Acceptance status
Met in tests and the replay.

## Tests / validation performed
- `pytest -q`: 3006 passed.
- `make lint` and `pyright`: passed.
- Update replay: policy reviews only; pricing COMPLETE 3666–24405.

## Evidence files produced
`tests/fixtures/container-postgres/update-plan.json` and `update-proposal.json`, a real update plan. It holds no secret values: the password fields are null, and the managed secret is referenced by ARN.

## Boundaries
New clusters are checked as before.

## Follow-up work
Re-run the hosted update.
