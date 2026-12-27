# ticket886: log which step refused a Nova apply credential request

PR: #886
Branch: fix/broker-refusal-stage

## Problem / goal

In the customer account 381491967415, the serverless Bedrock API applied but
reached APPLIED_UNHEALTHY twice, with `HEALTH_CREDENTIALS_UNAVAILABLE`. The
broker answered the build's health-credential request with 403 "The exact
customer execution role could not be verified". That one answer covers five
steps (ExternalId, role profile, AssumeRole, GetCallerIdentity, the tenant API
read) and logs nothing, so the cause was invisible.

## Current repo state

`issue_nova_apply_credentials` folds every failure in that block into one 403.

## Research / references used

- API Gateway access log: `403 POST /api/v1/nova-apply/credentials` at the health step. The API's Terraform state carries the tenant's `DavDeployProject` tag.

## Work planned for the PR

- Log one warning per refusal: run ID, purpose, step, error class and AWS error
  code. Never the message, an ARN or a credential.

## Acceptance criteria

- A refusal names its step and AWS code, and nothing else.

## Acceptance status

Met by test_a_refused_broker_call_logs_its_stage_and_aws_code_only.

## Tests / validation performed

- `pytest` (3251 passed), `make lint`.

## Evidence files produced

None.

## Boundaries

- The response is unchanged: the caller still sees one 403.

## Follow-up work

- Fix the cross-account Bedrock health cause that the log reveals.
