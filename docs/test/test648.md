# test648 — Nova resource identifier canonicalization

Date: 2026-12-04 UTC
Execution type: Hosted Nova plan-only acceptance; no AWS workload apply
Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project
Commit: v96 deployed control-plane release `249e6972c725388d64db6daf40e8ccb281e53996`; v97 candidate `535128297f12eecbb51f28c854148fead8907287`
AWS account: `654654474502`
AWS region: `us-east-1`

## Commands executed

- Read-only diagnostics fetched through the authenticated DavDeploy API.
- No raw model output, payload logs, Terraform plan/state bytes, credentials, or signed URLs were accessed.
- No local tests or customer workload mutation were performed.

## Observed result — v96 baseline

- Run: `3d66031a-5959-41c1-aa17-c4a0c2db1de6`.
- Terminal state: `FAILED`, error `NOVA_GENERATION_FAILED`, failure `proposal_invalid`.
- Model/prompt: `us.amazon.nova-2-lite-v1:0`, `terraform-nova2-contract-v96`.
- Attempts/retries: 5/4; 68,559 input tokens, 13,045 output tokens, 61,914 ms; cost unavailable.
- Safe validation feedback reported `string_pattern_mismatch` for `resources[*].resource_id`. No proposal hash, artifact, CodeBuild run, pricing, policy result, or Terraform plan was produced.
- Read-only Bedrock/IAM/runtime preflight passed. No direct Bedrock probe was made.

## Candidate changes

PR #648 adds safe canonicalization for opaque non-sensitive resource IDs and rewrites exact graph references. Its single v97 hosted request is recorded below.

## Observed result — v97

- Run: `950f11f4-1c14-475d-a2b9-b3f53d05af66`.
- Terminal state: `FAILED`, error `NOVA_GENERATION_FAILED`, failure `proposal_invalid`.
- Model/prompt: `us.amazon.nova-2-lite-v1:0`, `terraform-nova2-contract-v97`.
- Attempts/retries: 5/4; 69,687 input tokens, 13,215 output tokens, 62,205 ms; cost unavailable.
- Safe validation feedback again reported `string_pattern_mismatch` for `resources[*].resource_id`. No proposal hash, artifact, CodeBuild run, pricing, policy result, or Terraform plan was produced.
- Post-release read-only preflight passed. No direct Bedrock probe was made.

## Resources created

No AWS workload resources were created by either request.

## Teardown

No teardown was required. The customer review remains undecided and unexecuted.

## Final boundary

No approval, apply, or destroy occurred. The v97 request produced no inspectable plan.
