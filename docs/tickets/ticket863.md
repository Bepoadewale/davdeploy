# ticket863: Prepare a virtual machine plan with its container image

PR: #863
Branch: fix/vm-plan-preparation

## Problem / goal

The first hosted VM plan failed in preparation with
`PREPARATION_REJECTED: source artifact was supplied without a Lambda proposal`.
Plan preparation and dispatch recognized a container image only for an ECS
Express service, so the VM blueprint's verified image looked like a stray
Lambda artifact.

## Current repo state

`_proposal_runs_container` and the plan-dispatch check matched only
`aws_ecs_express_gateway_service`. The plan worker already used the VM-aware
`container_image_digest`.

## Research / references used

- Hosted plan run for project `fitness-backend-vm` (packaging succeeded; the
  plan was rejected in PREPARING).

## Work planned for the PR

- `_IMAGE_RUNNER_TYPES` covers the ECS Express service and the VM's launch
  template, in preparation and in dispatch. Everything downstream (apply image
  binding, manifest evidence) already goes through `_proposal_runs_container`.

## Acceptance criteria

- A VM proposal with its verified container receipt prepares. Without the
  receipt it is still refused.

## Acceptance status

Met locally.

## Tests / validation performed

- `pytest` (3158 passed), with a new regression test in
  `tests/test_vm_web_service_blueprint.py`.
- `make lint`.

## Evidence files produced

None.

## Boundaries

- No change to what a container plan must prove.

## Follow-up work

- Hosted VM deploy.
