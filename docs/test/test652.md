# test652 — Nova managed RDS secret binding type diagnosis

Date: 2026-12-04 UTC

Execution type: Hosted Nova plan-only acceptance; no customer AWS workload apply

Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project

Commit: deployed control-plane SHA `702270664fd35a894c10de6ebcd9068b6bd522f1`; v101 code commit `413377e9` passed CI and is pending review and release

AWS account: `654654474502`

AWS region: `us-east-1`

## v100 release and deployment evidence

- Main SHA `702270664fd35a894c10de6ebcd9068b6bd522f1` passed all seven merged-main CI checks in run `47284071522`.
- Protected plan `47284740628` succeeded on that exact SHA: 0 additions, 8 in-place updates, and 0 destroys or replacements. Saved plan and manifest were encrypted; only the sanitized summary was inspected.
- Apply `47285493762` waited at the protected `terraform-apply` environment because it required environment approval. The pending-deployment API identified that exact gate; after approval under standing control-plane release authorization, the apply job completed in 1m32s. No duplicate mutation was dispatched.
- Apply logs confirmed `tfplan: OK`, `Apply complete! Resources: 0 added, 8 changed, 0 destroyed`, and successful database migrations.
- All six control-plane Lambdas are Active/Successful with `CodeSha256=QB+zipwFdh1iYPS2MUEo0e7GOu1mtNi/yvMkzKGTpBg=`. Streaming the exact 46,041,738-byte object version `5Co4J2_Ursbk2EnXctlRHjVWTJacUye2` from the KMS-encrypted release ZIP produced the same SHA-256. `/healthz` returned `{"status":"ok","product":"davdeploy"}`.

## Commands executed

- `gh pr checks 652 --watch --interval 120` (one watcher; final-head CI is still running).
- Protected Terraform plan/apply workflows with one GitHub Actions watcher per run.
- Read-only Lambda configuration and package-hash, `/healthz`, Bedrock profile, IAM simulation, quota, CloudWatch, connection, source-plan, and generated-run checks.
- Authenticated API calls through the repository `ProductApiClient`; one review-only revision was created and submitted, followed by exactly one hosted plan-only request.
- No local test suite, direct Bedrock request, raw model response, customer payload, saved-plan/state bytes, credentials, or signed URLs were accessed.

## v100 read-only preflight

- Runtime configuration enabled Nova with model `us.amazon.nova-2-lite-v1:0`, plan runner, reviews, role verification, credential broker, and Terraform state; hosted certification remained false.
- The inference profile was ACTIVE. IAM simulation allowed `bedrock:InvokeModel` and `bedrock:InvokeModelWithResponseStream`. Available cross-region quotas were 2,000 requests/minute and 8,000,000 tokens/minute. API Lambda Errors and Throttles were both zero in the sampled hour.
- The existing Keychain session authenticated as a workspace administrator through the repository `ProductApiClient`. Python `urllib` received Cloudflare `1010 browser_signature_banned`; no token or credentials were printed. Retrying the same read-only check with the supported client returned HTTP 200.
- Connection `3964addb-9f00-4c87-b829-2c3cd3b0b48c` was VERIFIED / PROFILE_VERIFIED for account `654654474502`; `credentials_stored=false` and deployment permission was not granted.
- Source plan `17caa57d-a5f1-4ab9-9f30-9eb1179789cb` remained `APPROVAL_REQUIRED` with digest `0000592406b0c0ab957b4cce5ac893f2fbaa9831b0991a098ffa934054129505`. All 98 existing generated-plan runs were terminal before the fresh request.

## Observed result

### v100

- Review revision `936a90fa-6464-4108-baf5-d21f67daeee3` was submitted with the expected digest, no decision, and `UNEXECUTED_APPROVAL_ONLY`.
- Exactly one hosted plan-only request was accepted: run `914f27fc-f87f-4252-9db8-c0673d1b01b8`; idempotency key `nova-v100-ebf62f4a-1a33-4f38-a397-5eefd05a4df0`.
- Terminal state: `FAILED`, error `NOVA_GENERATION_FAILED`, failure `proposal_invalid`, prompt `terraform-nova2-contract-v100`.
- Usage: 5 attempts, 4 retries, 71,285 input tokens, 13,360 output tokens, 74,639 ms; cost unavailable.
- Bounded feedback reported `secret_consumer_binding_not_compiled` with `secret_binding_issue_categories=[resource_type_mismatch]` and `unsupported_secret_output`. v100 diagnostics did not identify which binding resource type mismatched. No artifact, proposal hash, or Terraform plan was produced.
- The failed request is terminal and must not be replayed. No raw model response or customer payload was read. No customer workload resources were created; no teardown was needed.

## v101 candidate

PR #652 splits safe mismatch categories across the selected database, Lambda, and inline role-policy references, and categorizes unsupported typed secret outputs without exposing values or resource IDs. The workflow guide records the supported API client and the exact-run pending-deployment check discovered during this cycle. GitHub CI and v101 hosted acceptance are pending; no local test suite was run.

## v101 CI evidence

- Code commit `413377e9` passed all seven required PR checks in run `47300382050`: docs conventions, cloud contracts, local-e2e, policy, Python, secrets, and supply chain.
- Evidence snapshot `45e71231` passed all seven required PR checks in run `47301179532`. The final PR check suite validates the resulting documentation update before merge.
- Earlier CI rounds exposed the missing ticket/evidence markers, a missing test import, and three incorrect test expectations. Each finding is recorded in `docs/tickets/ticket652.md` and was corrected before the 7/7 run.
- No local test suite was run.

## Resources created

No customer workload resources were created. The hosted run produced no artifact.

## Teardown

No teardown was needed because no customer workload resources were created.

## Final boundary

No customer plan approval, apply, or destroy occurred. If the next hosted request produces a valid review-only artifact, inspect only its safe summary and stop at the customer decision boundary.
