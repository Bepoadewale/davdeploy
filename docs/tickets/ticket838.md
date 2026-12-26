# ticket838: container worker and job queue blueprint (container-worker-queue-v1)

PR: https://github.com/Bepoadewale/davdeploy/pull/838
Branch: `feat/container-worker-queue`

## Problem / goal
Workload type 2 of the build list: a container web service plus a background worker and a job queue. A customer whose image says how to run its worker (`tech.davdeploy.worker-command`) and whose app needs background jobs gets the web service, an SQS queue with a dead-letter queue, and a Fargate worker service from the same image. Nothing needs to be set up by hand.

## Current repo state
- Containers had the web-service and PostgreSQL blueprints only.
- A containerized app with jobs was planned as a Lambda API (the `jobs` capability marks it event-driven), which cannot run its image.

## Research / references used
- AWS provider 6.75.0 `aws_ecs_service`, `aws_ecs_task_definition` and `aws_sqs_queue`, from a local `terraform plan` (Terraform 1.14.7) of the compiled blueprint.
- ECS authorizes `DescribeTaskDefinition` and `DeregisterTaskDefinition` only against `*`.
- ECS tasks the service launches get the service's tags only with `propagate_tags = SERVICE` and managed tags.

## Work planned for the PR
- **Image:** a bounded `tech.davdeploy.worker-command` label (a JSON array of up to 16 printable arguments; no interpolation) is recorded in the image receipt and the source artifact.
- **Blueprint `container-worker-queue-v1`:**
  - the jobs queue and its dead-letter queue;
  - a task role limited by the workload boundary, which may only use the jobs queue;
  - the web service gets `QUEUE_URL` and the task role;
  - a 0.25 vCPU / 512 MB Fargate worker (desired count 1, HTTPS egress only) from the same image digest.
- **Selection:** prompt v8. A containerized app with jobs goes to the container profile, not Lambda.
- **Policy:**
  - a worker inventory and shape check;
  - the network and task-definition references are proven;
  - the ECS ownership exemption applies only to tag-propagating services.
- **Pricing:**
  - the worker's vCPU, memory and public IPv4 lines;
  - default queue bounds for container revisions with jobs;
  - fix: the default queue bounds were applied after validation and never reached pricing.
- **Apply access (scope v14):**
  - a worker scope: `sqs:*` and `iam:*` on the tenant prefix;
  - task-definition star actions;
  - simulation probes for the queue, task role (boundary and PassRole), worker service and task definitions.
- **Ceiling (role profile v17):**
  - ECS create, update and delete service and task-definition reads;
  - PassRole of `davdeploy-*` roles only to `ecs-tasks.amazonaws.com`.
- **Plan reads (read scope v1.10, plan role profile v6):**
  - `ecs:DescribeServices` on the worker service;
  - `ecs:DescribeTaskDefinition` (star);
  - v3–v5 roles still verify.
- **Teardown:** records the worker service (verified INACTIVE or gone); its queues and role are already covered.
- **Template host:** retain the previous apply (05974b90…) and discovery (4cd05ee3…) keys.

## Acceptance criteria
- The real plan passes policy with reviews only, prices completely, and gets apply scope v14 within the STS size limit.
- A worker outside the tenant or the blueprint shape is refused.
- PassRole is allowed only to ECS tasks.

## Acceptance status
Met in tests and the local replay. The hosted cycle follows the template publish.

## Tests / validation performed
- `pytest -q`: 3028 passed, including the 19 tests in `tests/test_container_worker_blueprint.py`.
- `make lint`, `pyright`, `openapi-check` and `terraform-validate`: passed.
- Local replay: policy reviews only; pricing COMPLETE 4892–9257; apply `nova-apply-plan-scope.v14`.

## Evidence files produced
`tests/fixtures/container-worker/plan.json` and `proposal.json`.

## Boundaries
- PostgreSQL plus a worker is not offered: a JSON task definition cannot reference the Aurora endpoint and secret yet.
- The worker scales to one task.

## Follow-up work
- Publish both templates and update the apply and plan stacks.
- Run the hosted cycle on fitness-backend 96ca650.
