# ticket794: the PostgreSQL apply can read global clusters, and each revision keeps its own final snapshot

PR: https://github.com/Bepoadewale/davdeploy/pull/794
Branch: `fix/rds-describe-global-clusters`

## Problem / goal

The second hosted PostgreSQL apply created the VPC, subnets, security group, subnet group and the Aurora cluster. Then it failed with `RDS DescribeGlobalClusters 403 AccessDenied`: the AWS provider lists global clusters with no resource, which the tenant-named RDS statement cannot match.

The blueprint's `final_snapshot_identifier` was also fixed (`<name>-final`). The teardown keeps that snapshot, so the next teardown of the same project would be refused.

## Current repo state

`main` at `5669e5e` (PR #793).

## Research / references used

- Apply build `e3391b88`.
- CloudTrail for the apply session: every other EC2, RDS, Secrets Manager, KMS and IAM call succeeded.

## Work planned for the PR

- The relational session's `*` statement and its region-deny exemption add `rds:Describe*`. The ceiling adds only `rds:DescribeGlobalClusters`, and preflight probes it on `*`. Session: 2,043 of 2,048 bytes.
- `final_snapshot_identifier` becomes `<name>-final-<sha256(revision)[:12]>`. An update renames it in place, so a later revision's teardown never collides with an earlier kept snapshot. A teardown of the same revision twice is still refused before it starts.
- Scope v11, role profile v11, a regenerated template, and the v10 key retained.

## Acceptance criteria

- [x] Live `simulate-custom-policy`: 184 of 184 relational probes allowed under both policies.
- [x] Two revisions get different snapshot names under the tenant prefix.
- [x] Suite, lint, pyright, the OpenAPI check and Terraform validate pass.

## Acceptance status

All criteria met locally. The hosted cycle follows the deploy and the stack update.

## Tests / validation performed

- The blueprint test asserts per-revision snapshot names.
- `pytest`: 2,765 passed.

## Evidence files produced

None.

## Boundaries

PostgreSQL blueprint, relational session and ceiling only.

## Follow-up work

Teardown of the second partial deployment, then the full certification.
