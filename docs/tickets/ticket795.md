# ticket795: the plan role can refresh an Aurora cluster and its VPC

PR: https://github.com/Bepoadewale/davdeploy/pull/795
Branch: `fix/plan-role-refresh-reads-for-aurora`

## Problem / goal

The destroy plan for the second partial PostgreSQL deployment failed with `TERRAFORM_PLAN_REJECTED`. Refreshing the existing state needs three reads the plan role does not grant:

- `rds:DescribeGlobalClusters`. It has no resource ARN.
- `ec2:DescribeRouteTables` and `ec2:DescribeNetworkAcls`. These are needed for the VPC's main route table and default ACL.

The plan role had never refreshed an existing Aurora cluster or VPC before.

## Current repo state

`main` at `b3fb26f` (PR #794).

## Research / references used

- Plan build `25904aba`.
- CloudTrail for the `davdeployPlan` session: `AccessDenied` on these three calls, and nothing else denied.

## Work planned for the PR

- Role and session: add the two EC2 reads to the network metadata set. Add `rds:DescribeGlobalClusters` as the only unscoped RDS read, allowed on `*` only when the proposal has an Aurora cluster, and exempted from the resource deny.
- Size fitting: when the session is still over the limit, the action deny folds the exact EC2 reads into `ec2:Describe*`. The role grants only the exact reads, so the session grants nothing more. The Postgres blueprint session is 1,970 bytes.
- Plan read v1.7, plan role profile v3, the template updated, and its current key retained.

## Acceptance criteria

- [x] The Postgres blueprint's plan session fits the limit.
- [x] The resource deny still confines every scoped read to the proposal's ARNs.
- [x] Suite, lint, pyright and Terraform validate pass.

## Acceptance status

Met locally. The hosted destroy plan follows the template publish and the stack update.

## Tests / validation performed

`pytest`: 2,765 passed.

## Evidence files produced

None.

## Boundaries

Plan role and plan session only.

## Follow-up work

Teardown of the second partial deployment, then the full PostgreSQL certification.
