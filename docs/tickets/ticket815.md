# ticket815: plan-role reads for the container web service (plan profile v4)

PR: https://github.com/Bepoadewale/davdeploy/pull/815
Branch: `feat/container-plan-profile`

## Problem / goal
The first hosted container plan (fitness-backend, after PR #814) failed with
`PLAN_PERMISSION_PROFILE_DENIED`. The plan permission profile did not know the
container blueprint's resource types, and it scoped log groups only for Lambda.
Its refresh reads (needed for updates and teardowns) were also missing from the
customer plan role.

## Current repo state
- Plan profile v3 (`nova-plan-read-v1.7`) covers API, data, Lambda, RDS and
  private-network types.
- The customer plan role is verified exactly against that profile.

## Research / references used
CloudTrail for the ECS Express spike lists the provider's only refresh reads:
`ecs:DescribeExpressGatewayService`, `ecr:DescribeRepositories` and
`ecr:ListTagsForResource`. Route tables are refreshed through
`ec2:DescribeRouteTables` (already present); internet gateways through
`ec2:DescribeInternetGateways`.

## Work planned for the PR
- **Plan session (`nova-plan-read-v1.8`).** Supports the express service, the
  ECR repository, the internet gateway, the route table, routes and route table
  associations. Reads are scoped to the exact service ARN (cluster `default`)
  and repository ARN. The `/aws/ecs/<service>` log group is allowed.
  `ec2:DescribeInternetGateways` joins the region-bound network reads.
- **Customer plan role.** Gains the five reads, in the discovery template and in
  profile v4.
- **Older connections.** The verifier still accepts the exact v3 role and
  reports v3, so connections that have not updated their stack keep every
  existing plan. A role holding only part of the new reads matches no profile.
- **Free-form generation.** Never offered these blueprint-only types.
- **Template host.** Retains the current discovery template key, `49b32502…`.

## Acceptance criteria
- The container proposal gets a session policy of 2,048 bytes or less, holding
  only reads, on its own ARNs.
- v3 and v4 roles both verify.

## Acceptance status
Met in tests; the hosted plan follows the template and stack update.

## Tests / validation performed
- Full suite, lint, pyright, openapi-check, terraform-validate.
- New profile, template and plan-scope tests.

## Evidence files produced
None.

## Boundaries
A v3 connection can create a container plan, but it cannot refresh one for an
update or teardown until its stack is updated.

## Follow-up work
- Publish the template.
- Update the owner's discovery stack.
- Hosted container cycle.
