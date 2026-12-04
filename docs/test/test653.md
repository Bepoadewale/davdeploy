# PR #653 hosted Nova v102 acceptance evidence

Commit: pending
Status: v102 implementation and hosted acceptance pending.

## v101 hosted result

- v101 control-plane source is merged at `e6c940a85e734b712f07ad4bf53f2b4b97b6f7ac`.
- Protected plan `47303597929` and apply `47304871146` succeeded for that exact
  commit. Terraform reported 0 added, 8 changed, 0 destroyed; database
  migrations completed successfully. The exact KMS-encrypted release ZIP
  matched all six deployed Lambda CodeSha values, and `/healthz` returned
  `{"status":"ok","product":"davdeploy"}`.
- Read-only preflight found the configured `us.amazon.nova-2-lite-v1:0`
  inference profile ACTIVE; IAM simulation allowed both invoke actions on that
  exact profile; quotas were 2,000 requests/minute and 8,000,000 tokens/minute;
  API Lambda Errors and Throttles were zero in the sampled hour.
- The existing customer connection remained `VERIFIED` / `PROFILE_VERIFIED`,
  with no stored credentials and no deployment permission. The source plan
  remained `APPROVAL_REQUIRED`, and all 99 previous hosted runs were terminal.
- Fresh review revision `17e6f233-ae34-40de-b8c7-e504d65ac297` was submitted
  with the expected content digest, no customer decision, and
  `UNEXECUTED_APPROVAL_ONLY`.
- Exactly one v101 hosted plan-only request was made: run
  `adbbec56-beda-4f2e-9a3a-c0ce86a9023b`, idempotency key
  `nova-v101-a70e104b-37b3-460c-a7bd-c24d449319f6`. It reached terminal
  `FAILED` / `NOVA_GENERATION_FAILED`, failure `proposal_invalid`, prompt
  `terraform-nova2-contract-v101`, 5 attempts / 4 retries, 70,475 input
  tokens, 14,404 output tokens, 98,736 ms, estimated cost unavailable.
- The bounded diagnostic was `unknown_reference_output` for an `aws_arn`
  reference from `aws_apigatewayv2_integration.integration_uri` to an
  `aws_lambda_function` output. Categories identified the target as a function,
  consumer as API, and reference field as `lambda_integration_uri`. No artifact
  or proposal hash was produced.

## Boundaries

- The hosted request was not replayed. No customer plan was approved, applied,
  or destroyed; no customer workload resources were created.
- No raw model output, customer payload, credentials, signed URLs, saved-plan
  bytes, or Terraform state were accessed. No local test suite was run.
- v102 must retain strict typed-reference and initialized provider-schema
  validation. If its one hosted request produces a valid review-only artifact,
  inspect only the safe artifact summary and stop at the customer decision
  boundary.

## v102 implementation and validation

- Pending.
