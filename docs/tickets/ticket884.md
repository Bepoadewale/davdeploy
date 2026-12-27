# ticket884: one CloudFormation stack connects an AWS account

PR: #884
Branch: feat/one-stack-connect

## Problem / goal

Connecting an account took three stacks, created one after another. The customer
creates the discovery stack, waits for verification, then creates the plan stack,
waits again, then creates the apply stack. A customer who wants plans almost
always wants DavDeploy to deploy them, so the customer should create one stack.

## Current repo state

Three quick-create modes, `discovery`, `plan-only` and `nova-apply`, each gated
on the previous one's verification.

## Research / references used

- The cross-account run in account 381491967415 needed three console visits.
- A test stack of the new parent template in eu-north-1 created all three
  roles and their helper roles (CREATE_COMPLETE), then deleted cleanly.

## Work planned for the PR

- `infrastructure/cloudformation/customer-connect.yaml`: three nested stacks,
  each from the existing reviewed template (discovery mode, plan-only mode and
  the apply template). Both child URLs must be DavDeploy content-hash templates.
- The template host publishes it; Terraform variable `aws_connect_template_url`
  sets `DAVDEPLOY_AWS_CONNECT_TEMPLATE_URL`; the protected plan refuses a stale URL.
- New `access_mode: connect` for new connections. It records the discovery and
  plan role ARNs, needs the apply-role acknowledgement, and needs plan-role
  verification and apply-role onboarding both enabled.

## Acceptance criteria

- One link installs all three roles. The nested stacks pass exactly the child
  templates' parameters. The ExternalId is never in the response or the audit.

## Acceptance status

Met by tests/test_one_stack_connect.py and the eu-north-1 stack test.

## Tests / validation performed

- `pytest`, `make lint`, `make openapi-check`, doc checks.

## Evidence files produced

None.

## Boundaries

- The existing three-step modes stay for existing connections.

## Follow-up work

- The web app's Connect button uses `connect`.
