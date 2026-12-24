# ticket770: a refreshed SQS mapping may record its referenced function's exact ARN

PR: https://github.com/Bepoadewale/davdeploy/pull/770
Branch: `fix/policy-refreshed-mapping-function-arn`

## Problem / goal

The first hosted plan made after the certification workload was fully applied failed with `PLAN_POLICY_DENIED`. Reproducing it locally (the run's own proposal, ownership scope and untagged-resource records, planned against the current state) showed one denial: `sqs_lambda_function_reference_mismatch` on `aws_lambda_event_source_mapping.queue_consumer`. The blueprint references the function's `.arn`, so a refreshed mapping records `function_name` as that ARN, while the check compared it only to the plain function name. Every update or refresh plan of this blueprint would be denied.

## Current repo state

- `main` after #769.

## Research / references used

- Refreshed values: mapping `function_name = arn:aws:lambda:us-east-1:654654474502:function:davdeploy-dff5f13fda1c4e6f9c68-api`; function `function_name = davdeploy-dff5f13fda1c4e6f9c68-api`.

## Work planned for the PR

- Accept the referenced function's name, or its exact ARN in the trusted partition, account and region. Any other function, account or name is still denied.

## Acceptance criteria

- [x] Test: the exact ARN is accepted; another function's ARN, another account's ARN and another name are denied. It fails without the fix.
- [x] Local re-evaluation of the real refresh plan: `ELIGIBLE_FOR_HUMAN_REVIEW`, no denials.
- [ ] PR-head CI passes.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`, `make lint` and `pyright`.

## Evidence files produced

- `docs/tickets/ticket770.md`

## Boundaries

- Policy evaluation only.

## Follow-up work

- Gate 6 (destroy) then gates 4–5 (fresh create with health probes) on the certification workload.
