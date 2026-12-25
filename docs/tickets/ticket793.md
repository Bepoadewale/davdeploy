# ticket793: a destroy-only plan skips the creation-shape rules for the Aurora network and the database-secret grant

PR: https://github.com/Bepoadewale/davdeploy/pull/793
Branch: `fix/destroy-only-skips-create-shape-rules`

## Problem / goal

With #792 a teardown could bind the partial PostgreSQL apply, but the destroy plan was denied:
- `iam_secret_grant_role_must_be_new`: the role is deleted, not created.
- `vpc_supported_shape_incomplete` and `vpc_subnet_count_unsupported`: a destroy-only plan plans nothing to remain, so the VPC topology check saw a VPC change with zero planned resources.

The same findings would block every PostgreSQL teardown, not only this partial one.

## Current repo state

`main` at `318f3c0` (PR #792).

## Research / references used

A local replay of the hosted destroy plan (build `6f4f8f4a`) against the real partial state.

## Work planned for the PR

- `_check_vpc_topology` does not run on destroy-only plans: no network remains.
- `_check_iam` does not demand a newly created role for the secret grant on a destroy-only plan: removing the grant and its role cannot widen access.
- Apply plans keep both rules unchanged.

## Acceptance criteria

- [x] The replayed destroy plan is REVIEW_REQUIRED with only `destructive_change_requires_review`.
- [x] An apply plan still requires a new role for the grant.
- [x] New tests fail without the change and pass with it.
- [x] Suite, lint, pyright and the OpenAPI check pass.

## Acceptance status

All criteria met locally. The hosted teardown follows the deploy.

## Tests / validation performed

- `test_destroy_only_plan_may_remove_a_database_secret_grant_and_its_role`
- `test_apply_plan_still_requires_a_new_role_for_a_database_secret_grant`
- `test_destroy_only_plan_of_a_partial_network_skips_the_creation_shape`
- `pytest`: 2,765 passed.

## Evidence files produced

None.

## Boundaries

Destroy-only plans only, and only these two creation-shape rules. Every other policy check, the inventory match against prior state, and the review, approval and protected apply are unchanged.

## Follow-up work

Hosted teardown of the partial deployment, then the full PostgreSQL certification.
