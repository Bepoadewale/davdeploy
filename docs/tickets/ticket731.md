# ticket731 — price the serverless API blueprint completely

PR: https://github.com/Bepoadewale/davdeploy/pull/731
Branch: `feat/serverless-blueprint-pricing`

## Problem / goal

With #730, the serverless blueprint's real plan passes policy, but pricing stays `INCOMPLETE`, so the plan can't be approved. With customer usage ranges supplied, a local reproduction against the real provider and the live AWS Price List showed these gaps:
- **Unpriced configuration resources:** `resource_pricing_unavailable` for `aws_lambda_permission`, the event-source mapping, and the S3 ownership-controls, policy, public-access-block, SSE and versioning resources.
- **Provider-computed DynamoDB fields:** `dynamodb_configuration_unknown` from the AWS-managed key ARN and `stream_view_type`.
- **Table class:** `dynamodb_table_class_unpriced`, because provider 5.x plans a configured `STANDARD` as a known null.
- **S3 object lock:** `s3_object_lock_unpriced`, because the blueprint left `object_lock_enabled` unknown.
- **S3 request price:** `regional_price_ambiguous`. The live Price List now returns `Requests-Annotation-Tier1/2` alongside `Requests-Tier1/2` for the `S3-API-Tier*` group (queried 2026-12-24).

## Current repo state

- `main` at `a796e36`.

## Research / references used

- AWS Price List `get_products` for AmazonS3 in us-east-1: two products per request tier.
- Planned values and configuration from Terraform 1.14.7 with AWS provider 5.100.0.

## Work planned for the PR

- **Zero direct charge:**
  - `aws_lambda_permission` and the S3 ownership-controls, bucket policy, public-access-block and versioning resources. Versioned object storage is still covered by the S3 storage range.
  - SSE configuration only when it is SSE-S3 (`AES256`).
  - An event-source mapping only when it is on-demand SQS: either a literal SQS ARN, or a configured reference to exactly one `aws_sqs_queue` ARN, with no provisioned pollers.
- **DynamoDB:**
  - `_computed_dynamodb_paths` excuses only an unconfigured `kms_key_arn` (the AWS-managed key) and an unconfigured `stream_view_type` while streams are known disabled.
  - A known-null table class is Standard.
- **S3 request rates** match the exact usage type `Requests-TierN`, with only an optional regional prefix.
- **Blueprint:** `object_lock_enabled = false`, `stream_enabled = false`, `table_class = "STANDARD"`.

## Acceptance criteria

- [x] Local reproduction with customer usage ranges: `PRICING COMPLETE`, /bin/zsh.00–.13 a month, within budget, and no policy findings (executed).
- [x] Tests cover each rule and its fail-closed cases. The fake Price List returns the annotation decoy.
- [ ] PR-head CI passes.
- [ ] A hosted plan with customer usage ranges reaches a saved, priced plan.

## Acceptance status

- Met locally. Hosted verification follows the deploy.

## Tests / validation performed

- `pytest -q`: full suite passed, including 14 new tests.
- `make lint`, `pyright`: passed.

## Evidence files produced

- `docs/tickets/ticket731.md`

## Boundaries

- Usage quantities are customer-declared plan constraints. Prices still come only from the AWS Price List.
- The AWS-managed DynamoDB key's KMS requests are not modelled, the same as before this change.

## Follow-up work

- Customer UI to enter the serverless usage ranges keyed by planned address.
- Teardown must turn off DynamoDB deletion protection.
