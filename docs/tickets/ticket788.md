# ticket788: the PostgreSQL blueprint can be planned, applied and torn down under a bounded scope

PR: https://github.com/Bepoadewale/davdeploy/pull/788
Branch: `feat/postgres-blueprint-apply`

## Problem / goal

This is the first live certification of `serverless-api-postgres-async-v1`. The
hosted Nova plan run failed with `PLAN_POLICY_DENIED`. The apply session, the role
ceiling and teardown had no support for Aurora, its VPC or its managed secret.

## Current repo state

`main` at `aa70ff4` (PR #787).

## Research / references used

- Local replay of the failed CodeBuild plan.
- The Terraform AWS provider's unknown-map behaviour for Lambda `environment.variables`.
- The RDS and EC2 resource types and condition keys in the IAM Service Authorization Reference.

## Work planned for the PR

- Accept a wholly unknown Lambda variables map, but only when every other variable is a proven literal.
- Add a relational session variant (policy v10) and the RDS, EC2, Secrets Manager and KMS ceiling (profile v9), with EC2 ownership-tag Denies.
- Add simulation probes for each RDS and EC2 resource type.
- Teardown: turn off cluster deletion protection, refuse a leftover final snapshot, verify the network is gone, and report the snapshot as retained.

## Acceptance criteria

- [x] The replayed hosted plan is no longer denied, and apply access builds under the STS limit.
- [x] Live IAM simulation allows every probe under both the ceiling and the session, and denies untagged EC2 changes.
- [x] Suite, lint, pyright and the OpenAPI check pass.

## Acceptance status

All criteria met. The hosted apply follows a deploy and a customer role stack update.

## Tests / validation performed

- New tests:
  - wholly unknown map accepted with literals and rejected when it hides a reference;
  - relational scope and its foreign-tag and mixed-blueprint refusals;
  - EC2 tag Denies;
  - relational teardown collection, preparation and verification.
- `pytest`: 2,755 passed. `make lint`, `pyright` and `make openapi-check` pass.
- `simulate-custom-policy`: 183 of 183 probes allowed by both policies.

## Evidence files produced

None in the repository.

## Boundaries

- The role profile moves to v9, so customers update their apply-role stack once.
- The key-value blueprint's session policy is unchanged apart from its version.

## Follow-up work

- Hosted plan, apply, health, update and teardown of the PostgreSQL blueprint.
- A second teardown of the same tenant needs a unique final snapshot name.
