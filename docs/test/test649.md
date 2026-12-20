# test649 — Nova opaque resource ID recovery

Date: 2026-12-04 UTC
Execution type: Hosted Nova plan-only acceptance; no AWS workload apply
Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project
Commit: v97 deployed control-plane release `5f3a046f1a3c512d47dda438ab6c4d2533b40467`; v98 candidate pending
AWS account: `654654474502`
AWS region: `us-east-1`

## Commands executed

- Read-only hosted diagnostics and AWS Bedrock/IAM/runtime preflight.
- No raw model output, payload logs, Terraform plan/state bytes, credentials, or signed URLs were accessed.
- No local tests or customer workload mutation were performed.

## Observed result — v97 baseline

- Run: `950f11f4-1c14-475d-a2b9-b3f53d05af66`.
- Terminal state: `FAILED`, error `NOVA_GENERATION_FAILED`, failure `proposal_invalid`.
- Model/prompt: `us.amazon.nova-2-lite-v1:0`, `terraform-nova2-contract-v97`.
- Attempts/retries: 5/4; 69,687 input tokens, 13,215 output tokens, 62,205 ms; cost unavailable.
- Safe validation feedback again reported `string_pattern_mismatch` at `resources[*].resource_id`. No proposal hash, artifact, CodeBuild run, pricing, policy result, or Terraform plan was produced.
- Post-release preflight passed. No direct Bedrock probe was made.

## Candidate changes

PR #649 canonicalizes bounded opaque IDs to safe generic IDs without exposing their source text, rewrites exact references, and returns safe duplicate-ID repair guidance while preserving fail-closed validation. CI, deployment, preflight, and the single v98 hosted result are pending.

## Resources created

No AWS workload resources were created. v98 result pending.

## Teardown

No teardown was required. The customer review remains undecided and unexecuted.

## Final boundary

No customer approval, apply, or destroy occurred. Stop at the customer decision boundary if the v98 run produces an inspectable plan.
