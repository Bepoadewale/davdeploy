# test653 — hosted Nova v102 acceptance evidence

Date: 2026-12-04 UTC

Execution type: Hosted Nova plan-only acceptance; no customer AWS workload apply

Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project

Commit: v102 control-plane merge SHA `5710cc7ca74ec6f8121606bf7541be14fafbcdd4`

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

- No customer workload resources were created. The protected control-plane
  release updated eight existing resources in place.

## Commands executed

- Protected Terraform plan and exact saved-plan apply workflows, one watcher
  each: `47303597929` and `47304871146`.
- Read-only AWS package, Lambda, Bedrock, IAM, quota, and CloudWatch checks;
  hosted API preflight through the repository `ProductApiClient`.
- Exactly one v101 hosted plan-only request, followed by one status watcher.
- No local test suite or direct Bedrock probe.

## Observed result

### v101 hosted result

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

### v102 release, preflight, and hosted result

- PR #653 merged as `5710cc7ca74ec6f8121606bf7541be14fafbcdd4` after the
  corrected final-head CI run `47311345023` and merged-main CI run
  `47312097119` each passed all seven checks.
- Protected plan `47312906428` and saved-plan apply `47313980423` succeeded on
  that exact merge SHA. Terraform reported 0 added, 8 changed, and 0 destroyed;
  database migrations completed successfully. The exact KMS-encrypted release
  ZIP matched all six deployed Lambda CodeSha values. All six were
  Active/Successful, and `/healthz` returned
  `{"status":"ok","product":"davdeploy"}`.
- Fresh read-only preflight confirmed the Nova model and plan runner enabled,
  hosted certification disabled, the US Nova 2 Lite profile ACTIVE, both exact
  profile IAM invoke actions allowed, quotas of 2,000 requests/minute and
  8,000,000 tokens/minute, and zero API Lambda errors or throttles in the
  sampled hour. The customer connection remained VERIFIED / PROFILE_VERIFIED,
  with no credentials stored and no deployment permission. The source plan was
  still `APPROVAL_REQUIRED`; all 100 existing runs were terminal.
- Review revision `4efad11c-700f-4487-9e67-6d07449bc09c` was submitted with
  the expected content digest, no decision, and `UNEXECUTED_APPROVAL_ONLY`.
- Exactly one v102 hosted request was made: run
  `81a662dd-f5cb-4bd5-a032-8ea3375b6747`, idempotency key
  `nova-v102-f51c7565-c427-4b32-8437-d7b34b1eccae`. It reached terminal
  `FAILED` / `NOVA_GENERATION_FAILED`, failure `proposal_invalid`, prompt
  `terraform-nova2-contract-v102`, 5 attempts / 4 retries, 70,628 input
  tokens, 12,964 output tokens, 65,981 ms, estimated cost unavailable.
- Bounded feedback contained `credential_value` at an RDS cluster password
  argument, plus two missing `resources[*].rationale` fields. No artifact or
  proposal hash was produced. The v101 Lambda integration diagnostic did not
  appear in this terminal feedback; no raw model output was read.

## Teardown

- No teardown was needed: neither hosted request produced an artifact or
  customer workload resources.

## Final boundary

- Neither hosted request was replayed. No customer plan was approved, applied,
  or destroyed; no customer workload resources were created.
- No raw model output, customer payload, credentials, signed URLs, saved-plan
  bytes, or Terraform state were accessed. No local test suite was run.
- Future candidates must retain strict typed-reference and initialized
  provider-schema validation. If a hosted request produces a valid review-only
  artifact, inspect only the safe artifact summary and stop at the customer
  decision boundary.

## v102 implementation and validation

- Added a bounded normalizer for the exact typed Lambda-to-API Gateway v2
  `integration_uri` edge. It declares and selects the provider-computed
  `invoke_arn` only when the referenced resource is an unambiguous declared
  Lambda and the reference type is `aws_arn`.
- Existing initialized provider-schema validation remains downstream and
  authoritative; malformed graph shapes and wrong reference types remain
  unchanged for strict rejection.
- Prompt contract version is `terraform-nova2-contract-v102`. Regression
  coverage now expects the exact repair on the first model result and retains
  fail-closed coverage for a different field and value type.
- Initial PR check run `47310510100` passed docs conventions, policy, cloud
  contracts, secrets, and supply-chain checks. Python and local-e2e found two
  test fixtures that still expected prompt version v101; both expectations
  were corrected before the next final-head run.
- Corrected final-head CI run `47311345023` passed all seven required checks.
  PR #653 merged to main at `5710cc7ca74ec6f8121606bf7541be14fafbcdd4`;
  merged-main CI run `47312097119` also passed all seven checks.
- Protected exact-main v102 plan run `47312906428` succeeded: complete,
  applyable, no errors; 0 additions, 8 updates, 0 destroys/replacements; one
  pre-existing `aws_iam_role.nova_plan_only[0]` inline-policy drift; eight
  outputs were no-op. Its v2 manifest matched merge SHA
  `5710cc7ca74ec6f8121606bf7541be14fafbcdd4`, run `47312906428`, attempt 1,
  production, and `infrastructure/terraform/serverless-control-plane`.
  Manifest and plan were KMS-encrypted under
  `05e9ba01-576f-45a7-85a2-cf53d59a52c5`; raw plan/state bytes were not read.
- Exact saved-plan apply run `47313980423` is active under its single watcher.
  Its `terraform-apply` environment approval was granted for the verified
  saved plan; apply result is pending.
- No local test suite was run. Apply verification, fresh read-only preflight,
  and the v102 hosted acceptance request remain pending.
