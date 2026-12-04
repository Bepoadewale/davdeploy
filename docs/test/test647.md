# test647 — Nova resource rationale generation

Date: 2026-12-04 UTC
Execution type: Hosted Nova plan-only generation baseline; no AWS workload apply
Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project
Commit: v95 deployed control-plane release `d7796a0da7571e2b84c46825d432a604de3d7102`
AWS account: `654654474502`
AWS region: `us-east-1`

## Commands executed

- Read-only hosted run diagnostics fetched through the authenticated DavDeploy API.
- Only bounded diagnostic fields and allowlisted validation-feedback fields were read. No raw Nova output, payload logs, Terraform plan/state bytes, tokens, or signed URLs were accessed.
- No local tests or customer workload mutation were performed.

## Observed result — v95 baseline

- Run: `2e641c0b-2f0b-4503-92a1-37d34ad4f5ff`; idempotency key was recorded in the private goal ledger.
- Terminal state: `FAILED`, error `NOVA_GENERATION_FAILED`, failure `proposal_invalid`.
- Model/prompt: `us.amazon.nova-2-lite-v1:0`, `terraform-nova2-contract-v95`.
- Attempts/retries: 5/4; 68,108 input tokens, 14,048 output tokens, 66,033 ms; cost unavailable.
- Safe validation feedback reported missing `resources[*].rationale` on multiple resources. No proposal hash, artifact, CodeBuild run, pricing, policy result, or Terraform plan was produced.
- The hosted preflight had passed before this request; this is a proposal-contract failure, not an access/configuration failure.

## Candidate changes

PR #647 strengthens the initial and repair instructions and structured tool description for rationales. It keeps `rationale` required, does not synthesize missing values, and does not relax validation. Candidate CI and one post-deployment hosted run will be appended here after completion.

## Resources created

No AWS workload resources were created.

## Teardown

No teardown was required. The customer review remains undecided and unexecuted.

## Final boundary

No approval, apply, or destroy occurred. Stop at the customer decision boundary if a future run produces an inspectable plan.
