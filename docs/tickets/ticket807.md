# ticket807: container web service blueprint: plan, pricing and apply scope

PR: https://github.com/Bepoadewale/davdeploy/pull/807
Branch: `feat/container-web-service-blueprint`

## Problem / goal
DavDeploy deploys serverless APIs (Lambda, with DynamoDB or Aurora) but not a
customer's own container. Customers with a Dockerfile (an `aws-app-runner` or
`aws-ecs-fargate` profile) need a deploy path that needs nothing from the
DavDeploy operator.

## Current repo state
The AWS provider is pinned per proposal (PR #806): 5.100.0, or 6.75.0 when a
proposal uses ECS Express. The verified OCI image archive and its ECR push
helper exist (`container_image_archive.py`). ECS Express was spiked live in
account 654654474502 with the fitness-backend image (create 5m12s, destroy
8m14s, `/healthz` 200).

## Research / references used
- ECS service authorization reference and `servicereference` JSON for ECS:
  CreateExpressGatewayService authorizes on `service`; its dependencies
  CreateGateway and AssociateGatewayWithCluster on `gateway`, and
  RegisterTaskDefinition on `task-definition`.
- CloudTrail from the live spike (the API calls a create makes).
- IAM `simulate-custom-policy` of the new ceiling plus session policy.

## Work planned for the PR
- Blueprint `container-web-service-v1`. It creates an ECS Express service in the
  default cluster, a VPC with an internet gateway, two public subnets, a route
  table, a route and associations, an ECR repository and a log group. The
  image is pinned by digest, and the two ECS roles come from the customer's
  apply-role stack.
- The apply step pushes the image itself with a fixed `terraform_data` step.
  Policy refuses any proposal `terraform_data` and checks that the push block
  equals the recomputed one.
- Container plan policy: the exact inventory, service, container, storage and
  network shape. Ownership bindings for `aws_route` and
  `aws_route_table_association`.
- Pricing:
  - ECS Express pricing accepts the blueprint shape.
  - It uses the service's own CPU and memory.
  - It prices the log group.
  - A container revision without sizing gets DavDeploy's default bounds for one
    always-on task. They are applied where the trusted pricing context is built,
    so plan, approval and apply all see the same inputs.
- Apply access v12:
  - A container session scope covers the tenant's service, repository and log
    group, tag-pinned EC2, PassRole on the two stack roles only, and the ECS
    service-linked role. It is 1,545 bytes against the 2,048-byte STS limit.
  - The role ceiling gains an attached managed policy
    `davdeployNovaApplyContainers-<connection>`, because the inline ceiling is
    at IAM's 10,240-byte limit. The broker verifies that policy byte for byte
    and probes the container session as a whole.
- The customer apply-role template is re-rendered with the container policy
  and the two ECS roles.

## Acceptance criteria
- A compiled container proposal plans with Terraform 1.14.7 and provider 6.75.0.
- Policy leaves only review findings, and pricing is COMPLETE without customer
  sizing.
- Apply access is READY at v12 and refuses another tenant's service, another
  cluster and a mixed database plan.
- IAM simulation of the ceiling with the session allows every probe and denies
  cross-tenant probes.

## Acceptance status
Met locally (see the PR verification report). Hosted selection, image build,
teardown and health come in follow-up PRs.

## Tests / validation performed
- Full pytest suite, `make lint`, pyright, `make openapi-check`,
  `scripts/terraform-validate.sh`.
- Local replay of the hosted plan runner against real AWS (read-only plan).
- IAM `simulate-custom-policy`, 80 probes.

## Evidence files produced
`tests/fixtures/container-web-service/plan.json` and `proposal.json`. This is a
real plan of the compiled blueprint.

## Boundaries
- No hosted behaviour changes until a revision selects the container blueprint.
- Existing connections must update their apply-role stack to v12; the broker
  reports the role as outdated until they do.
- us-east-1 only, public repositories only.

## Follow-up work
- Image build in isolated CodeBuild, verified receipt, staging into the plan and
  apply workspaces.
- Container teardown kinds and verification.
- HTTPS health gate against the service endpoint.
- Blueprint selection for container profiles.
- Frontend support.
- Hosted certification on fitness-backend.
