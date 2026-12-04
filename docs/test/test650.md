# test650 — Nova Lambda invoke output for API Gateway v2

Date: 2026-12-04 UTC

Execution type: Hosted Nova plan-only acceptance; no customer AWS workload apply

Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project

Commit: deployed control-plane release `8ccdcb3f7ee9ac9a02a260c5c59faf9be4dcd2e3` (v99); PR #651 candidate follows

AWS account: `654654474502`

AWS region: `us-east-1`

## Commands executed

- GitHub merged-main CI, protected control-plane plan and exact saved-plan apply.
- Read-only Lambda package/configuration, Bedrock profile, IAM simulation, service quota, CloudWatch, connection, plan, revision, and active-run checks.
- Authenticated read-only DavDeploy API calls using the existing macOS Keychain CLI session.
- One hosted generated-plan request after the clean v99 preflight.
- No local test suite, raw model output, customer payload, saved-plan/state bytes, credentials, or signed URLs were accessed.
- No direct Bedrock probe was made.

## Control-plane release evidence

- Main SHA `dcef67b54d45d315344197b3479549f475dcf604` passed all seven CI jobs in run `47262184679`.
- Protected plan `47262793331` succeeded: 0 additions, 8 in-place updates, 0 destroys/replacements; the known inline-policy drift remained; hosted certification stayed disabled. Saved plan and manifest were KMS-encrypted, and only the sanitized plan summary and manifest were inspected.
- Exact saved-plan apply `47263589215` succeeded; workflow verified `tfplan: OK` and database migrations completed.
- All six control-plane Lambdas are Active/Successful with `CodeSha256=WejcHHKvWtYTnYXO/NG+a1SnoteLYMCN9FrHfjGC2eU=`. The immutable release ZIP is KMS-encrypted under `3ca51d87-5080-4dd6-9e0b-ecaa743f54db`; its streamed SHA-256 matches the Lambda package hash. `/healthz` returned HTTP 200.

## Read-only preflight

- `/api/v1/me` authenticated the existing workspace administrator. Runtime configuration has Nova enabled with model `us.amazon.nova-2-lite-v1:0`; plan runner, plan reviews, role verification, credential broker, and Terraform state are enabled; hosted certification is false.
- Inference profile `us.amazon.nova-2-lite-v1:0` is ACTIVE. IAM simulation for `davdeploy-api` allows `bedrock:InvokeModel` and `bedrock:InvokeModelWithResponseStream` on the inference profile.
- Amazon Nova 2 Lite cross-region quota is 2,000 requests/minute and 8,000,000 tokens/minute. API Lambda Errors and Throttles were zero in the sampled post-release window.
- Connection `3964addb-9f00-4c87-b829-2c3cd3b0b48c` is VERIFIED / PROFILE_VERIFIED for account `654654474502`; `credentials_stored=false` and deployment permission is not granted.
- Source deployment plan `17caa57d-a5f1-4ab9-9f30-9eb1179789cb` remains `APPROVAL_REQUIRED`. Source digest is `0000592406b0c0ab957b4cce5ac893f2fbaa9831b0991a098ffa934054129505`. All 96 listed generated-plan runs were terminal; none were active.

## Observed result — v98

- Fresh review revision `b5b7f26c-0517-44c2-a18b-f1e3c83433e7` was submitted with no decision and `UNEXECUTED_APPROVAL_ONLY`.
- Exactly one plan-only run was accepted: `3a95b613-0421-4107-b3dd-c910ac286c33`; idempotency key was `nova-v98-b46146e3-cce0-45bb-900d-57080af3d8f9`.
- Terminal state: `FAILED`, error `NOVA_GENERATION_FAILED`, failure `proposal_invalid`; prompt `terraform-nova2-contract-v98`.
- Five attempts / four retries; 67,992 input tokens, 12,642 output tokens, 57,006 ms; cost unavailable.
- Safe typed feedback reports `unknown_reference_output` for target `aws_lambda_function` → consumer `aws_apigatewayv2_integration`, with `aws_arn` reference type and no declared target outputs. Fixed guidance says to use only an output confirmed by the initialized provider schema, preserving the same target, consumer, and customer requirement. No artifact or Terraform plan was produced.
- Root-cause references: the AWS provider documents Lambda `invoke_arn` for API Gateway invocation and uses it for API Gateway v2 `integration_uri`; see links in `docs/tickets/ticket650.md`.

## Candidate changes

PR #650 classifies only the `aws_lambda_function.invoke_arn` reference consumed by an existing `aws_apigatewayv2_integration.integration_uri`, adds exact-pair repair guidance, and advances the prompt contract to v99. The initialized provider schema remains the final authority. Regression coverage checks the exact repair, a nonmatching integration field, value-free feedback, and the v99 identity. No local tests were run. GitHub CI run `47269659924` passed all seven jobs on commit `12edffda458aa6e4809fa59ff4617a5bc3439ad2`.

## Resources created

No customer workload resources were created. No teardown was required. The submitted customer revision has no approval decision and remains unexecuted.

## Teardown

No teardown was needed because the hosted run produced no artifact and created no customer resources.

## Final boundary

No customer approval, apply, or destroy occurred. The v98 and v99 runs are terminal and must not be replayed. The v99 control-plane release and preflight completed, but its one hosted request failed. The next step is the reviewed v100 candidate, followed by required GitHub CI, protected release, clean read-only preflight, and at most one new plan-only hosted request. If a valid proposal is produced, stop at the customer decision boundary.


## v99 protected release evidence

- Merged control-plane SHA `8ccdcb3f7ee9ac9a02a260c5c59faf9be4dcd2e3` passed all seven main CI jobs in run `47271102411`.
- Protected plan `47272009327` was complete/applyable: 0 additions, 8 in-place changes, 0 destroys/replacements, one existing inline-policy drift, and 8 no-op outputs. Hosted certification remained disabled. The exact manifest bound merge SHA, plan run and attempt; saved plan and manifest were KMS-encrypted under `05e9ba01-576f-45a7-85a2-cf53d59a52c5`.
- Exact saved-plan apply `47272815492` succeeded. It verified `tfplan: OK`, applied 8 changes with 0 additions/destroys, and completed the database migration check. All six Lambdas are Active/Successful and match the streamed SHA-256 of the exact versioned KMS-encrypted release ZIP. `https://api.davdeploy.tech/healthz` returned `{"status":"ok","product":"davdeploy"}`.

## v99 read-only preflight

- Authenticated `/api/v1/me` returned HTTP 200. Runtime configuration enabled Nova with `us.amazon.nova-2-lite-v1:0`, plan runner, reviews, role verification, credential broker, and Terraform state; hosted certification remained false.
- Inference profile `us.amazon.nova-2-lite-v1:0` was ACTIVE. IAM simulation allowed `bedrock:InvokeModel` and `bedrock:InvokeModelWithResponseStream` for `davdeploy-api`. Nova 2 Lite quotas were 2,000 cross-region requests/minute and 8,000,000 cross-region tokens/minute. Sampled API Lambda Errors and Throttles were zero. No direct Bedrock probe was made.
- Connection `3964addb-9f00-4c87-b829-2c3cd3b0b48c` remained VERIFIED / PROFILE_VERIFIED for account `654654474502`; no customer credentials were stored and deployment permission was not granted. Source plan `17caa57d-a5f1-4ab9-9f30-9eb1179789cb` remained `APPROVAL_REQUIRED` with unchanged digest. All 97 existing generated-plan runs were terminal.

## Observed result — v99

- Fresh review revision `f04518fa-6ad7-4613-a64d-b389147c36c3` was submitted with no decision and `UNEXECUTED_APPROVAL_ONLY`.
- Exactly one hosted plan-only run was accepted: `2feb0058-a08e-452b-b0a6-666aa3441346`; idempotency key `nova-v99-c7325e22-ada5-4534-88fa-fc4ad7905812`.
- Terminal state `FAILED`, error `NOVA_GENERATION_FAILED`, failure `structured_response_invalid`, structured-response category `tool_use_shape_invalid`, prompt `terraform-nova2-contract-v99`; 3 attempts / 2 retries, 28,000 input and 4,440 output tokens, 51,642 ms, cost unavailable.
- Sanitized validation feedback identified a credential value and `secret_binding_issue_categories=[lambda_environment_conflict]`. No proposal hash, artifact or Terraform plan was produced. Raw model output and customer payload were not accessed. Do not replay this run.
- No customer approval, apply or destroy occurred. The v100 candidate tracks the specific Lambda environment binding conflict and improves bounded tool-use diagnostics.
