# ticket816: let the container apply role create a route table in its tagged VPC

PR: https://github.com/Bepoadewale/davdeploy/pull/816
Branch: `fix/container-route-table-create`

## Problem / goal
The first hosted container apply (run 3ba5bc91, fitness-backend) stopped at
`EC2 CreateRouteTable 403 UnauthorizedOperation`. The attached container
policy denied `ec2:CreateRouteTable` on `route-table/*` whenever
`aws:ResourceTag/DavDeployProject` was null. A route table being created has
no resource tags, so every create was denied.

## Current repo state
- Apply role profile v12, with `davdeployNovaApplyContainers-<conn>` attached.
- The role self-check probed every EC2 action with both request and resource
  tags, which hid the denial (the earlier 80/80 result).

## Research / references used
IAM `simulate-custom-policy` and `simulate-principal-policy` on the live role.

## Work planned for the PR
- **Container policy.** Untagged-resource denies now cover only the
  owned-resource actions. A separate deny limits `CreateRouteTable` to a tagged
  VPC. The new table stays bound by the request-tag deny.
- **Role self-check.** EC2 creates are probed as AWS evaluates them: with
  `aws:RequestTag` only.
- **Versions.** Apply role profile v13, with a re-rendered template.
- **Template host.** Retains the v12 template key `d63e24c4…`.

## Acceptance criteria
- A route table is created in the tenant's tagged VPC.
- An untagged request, or an untagged VPC, is still denied.
- The self-check detects the old policy.

## Acceptance status
Met: IAM simulation results are below.

## Tests / validation performed
- Full suite, lint, pyright, terraform-validate.
- New regression test.
- IAM simulation on the live role and the new policy.

## Evidence files produced
None.

## Boundaries
Connections with the v12 stack must update it, as with each apply-role change.

## Follow-up work
Publish the template, update the owner's NovaApply stack, and resume the hosted
container cycle.
