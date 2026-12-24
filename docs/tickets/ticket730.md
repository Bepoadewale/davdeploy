# ticket730 — let the serverless blueprint's Terraform plan pass the generated-plan policy

PR: https://github.com/Bepoadewale/davdeploy/pull/730
Branch: `fix/nova-blueprint-plan-policy`

## Problem / goal

After #728 and #729, hosted Terraform for fitness-backend initialises and plans. The runner now fails closed with `failure_code=PLAN_POLICY_DENIED` (build d6fc03eb).

A local reproduction against the real provider gave these findings:
- `api_gateway_route_target_not_owned`;
- `lambda_configuration_unknown` and `policy_critical_value_unknown` on the API function;
- `policy_critical_value_unknown` on both queues;
- `sqs_queue_source_and_dlq_denied`;
- several more that earlier blueprint changes had cleared.

## Current repo state

- `main` at `067d7e4`.

## Research / references used

- Terraform 1.14.7 `show -json` output for the blueprint, using AWS provider 5.100.0 (pinned schema):
  - Configuration references list both `aws_apigatewayv2_api.http_api.id` and `aws_apigatewayv2_api.http_api`.
  - A Lambda role referencing a role created in the same plan is unknown and omitted from planned values.
  - The SQS `redrive_policy` and `redrive_allow_policy` fields are optional and computed: unset (or `""`) means unknown on create.
  - Known list elements are marked `false` in `after_unknown`, for example `"architectures": [false]`.

## Work planned for the PR

- Route: accept Terraform's full traversal (`_expected_reference_traversal`) as well as the bare `.id` form. The route's `api_id` may be unknown only because its API is created in the same plan.
- Lambda role: `_planned_role_lambda_unknown_paths` proves an unknown `role` when all of these hold:
  - the proposal binds the role to a fixed-name `aws_iam_role`'s `arn` output;
  - the configuration references exactly that ARN;
  - that role is created in this plan.
  
  This is merged with the existing RDS proof in `_lambda_unknown_paths`. `_lambda_required_field_matches` accepts a proven unknown field that is absent from both the planned values and `after`.
- SQS: `_unconfigured_sqs_redrive_unknown_paths` allows an unknown redrive field only when the queue is newly created, the field isn't configured, and the plan contains no standalone redrive resource.
- Unknown tree: `false` markers are valid only inside lists.
- Blueprint:
  - DynamoDB: point-in-time recovery (35 days), server-side encryption and deletion protection.
  - DLQ visibility timeout.
  - Lambda `tracing_config` set to PassThrough (accepted by the log-group ownership rule).
  - Event-source mapping batching window set to 0.
  - The source queue no longer sets `denyAll`, which conflicted with the source/DLQ contract.

## Acceptance criteria

- [x] The local plan against the real provider has **0 policy findings** (executed).
- [x] New tests cover the role, SQS and route proofs and their fail-closed cases (`tests/test_generated_plan_unknown_proofs.py`).
- [ ] PR-head CI passes.
- [ ] Hosted rerun passes policy.

## Acceptance status

- Policy is met locally.
- Pricing is still INCOMPLETE: usage assumptions and zero-cost configuration resources are needed. That is the next PR.

## Tests / validation performed

- `pytest -q`: full suite passed, including 10 new tests.
- `make lint`, `pyright`: passed.
- Local plan: `PLAN OK`, no policy findings.

## Evidence files produced

- `docs/tickets/ticket730.md`

## Boundaries

- Every new allowance is bound to resources created in the same plan, with the exact configuration references. An unknown that might name existing infrastructure still fails closed.

## Follow-up work

- Pricing evidence for the serverless blueprint.
- Teardown must turn off DynamoDB deletion protection before destroying the table.
