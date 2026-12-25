# ticket790: price Aurora's AWS-managed key default when the configuration leaves the keys unset

PR: https://github.com/Bepoadewale/davdeploy/pull/790
Branch: `fix/aurora-pricing-managed-keys`

## Problem / goal

The hosted plan of `serverless-api-postgres-async-v1` passed policy and the permission preflight, but pricing was `INCOMPLETE` with `aurora_cost_driver_unknown`. When a cluster does not set `kms_key_id` or `master_user_secret_kms_key_id`, Terraform marks both unknown until apply, and AWS then uses its managed keys, which carry no key charge. The validator required both to be known and null.

## Current repo state

`main` at `84488bc` (PR #789).

## Research / references used

The hosted plan artifact `2609196d` and the replayed plan JSON: both keys are absent from `after`, `true` in `after_unknown`, and absent from the configuration expressions.

## Work planned for the PR

- Price those two keys as the managed-key default only when the root configuration for the cluster leaves them unset. A configured key, or a plan with no configuration, still blocks.

## Acceptance criteria

- [x] The real plan's cluster validates.
- [x] A configured key (reference or constant), or no configuration, still gives `aurora_cost_driver_unknown`.
- [x] Suite, lint, pyright and the OpenAPI check pass.

## Acceptance status

All criteria met locally. The hosted replan follows the deploy.

## Tests / validation performed

- `test_aurora_managed_key_default_is_priced_only_when_the_configuration_leaves_it_unset` (4 cases).
- `pytest`: 2,759 passed. `make lint`, `pyright` and `make openapi-check` pass.

## Evidence files produced

None.

## Boundaries

Aurora cluster pricing validation only.

## Follow-up work

Hosted deploy, health, update and teardown of the PostgreSQL blueprint.
