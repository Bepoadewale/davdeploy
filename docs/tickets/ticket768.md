# ticket768: record the DynamoDB HTTP API workload's observed permission contract from its certification applies

PR: https://github.com/Bepoadewale/davdeploy/pull/768
Branch: `feat/dynamodb-http-api-permission-contract`

## Problem / goal

The certification plan: run real create, update and cleanup for each advertised workload shape, then turn the observed actions into automated checks. Hosted apply d0c855af reached `APPLIED_UNVERIFIED` for the DynamoDB HTTP API blueprint. Together with the partial apply 6dfbcb9a, whose calls created the first 15 resources, it records every create and read call for this shape.

## Current repo state

- `main` after #767 (scope v8, profile v8).

## Research / references used

- CloudTrail management events for sessions `davdeploy-nova-apply-d0c855af…` and `davdeploy-nova-apply-6dfbcb9a…`.

## Work planned for the PR

- `contracts/nova-permissions/dynamodb-http-api.json`: 58 distinct calls across API Gateway, DynamoDB, IAM, KMS, Lambda, CloudWatch Logs, S3, SQS and STS, including service-made KMS calls via Lambda and DynamoDB.
- The recorder merges into an existing contract (calls and sources unioned), so a resumed run adds to it rather than replacing it.
- S3 CloudTrail event names that differ from their IAM action map to the action AWS authorizes (`GetBucketEncryption` → `s3:GetEncryptionConfiguration`, and similar). Without this, four calls that succeeded showed up as false gaps.

## Acceptance criteria

- [x] The contract test passes against the v8 ceiling and session scope (every observed call allowed by both).
- [x] The event-name mapping has a test.
- [ ] PR-head CI passes.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,714 passed), `make lint` and `pyright`.

## Evidence files produced

- `contracts/nova-permissions/dynamodb-http-api.json`
- `docs/tickets/ticket768.md`

## Boundaries

- Read-only CloudTrail lookups.

## Follow-up work

- Add the update (gate 5 re-apply) and teardown (gate 6) calls once those runs complete.
