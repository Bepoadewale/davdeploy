# test654 — hosted Nova v103 acceptance evidence

Date: 2026-12-04 UTC

Execution type: Hosted Nova plan-only acceptance; no customer AWS workload apply

Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project

Commit: v103 control-plane merge SHA `0d146afe4927b0bed3dd8dd3fefe9e2cbb75d5b8`

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

- No v103 customer workload resources were created. No saved plan or artifact
  was produced.

## Commands executed

- PR #654 checks passed on final source head `cf87a6e39b3604e51e774a53bd9cf2cc1714cb32` (run `47318915771`); merged-main CI run `47320080940` and protected plan/apply runs `47321973428` / `47323207887` passed. The saved plan was applyable with 0 add, 8 changes, and 0 destroy/replace; apply and migrations succeeded.
- Read-only preflight confirmed the Nova profile ACTIVE, API-role invocation permission allowed, verified customer connection, and all 101 prior hosted runs terminal.
- Exactly one fresh v103 hosted request was made after release: run `14fefece-d2e4-43d3-87c0-8e26b8be49a7`, idempotency key `nova-v103-def883d6-167c-473-b95e-678191322e0c`. No local test suite or direct Bedrock probe.

## Observed result

- Run `14fefece-d2e4-43d3-87c0-8e26b8be49a7` terminated `FAILED` with `NOVA_GENERATION_FAILED` / `proposal_invalid` after 5 attempts and 4 retries (75,929 ms). No proposal hash or artifact was produced; cost was unavailable.
- Sanitized validation feedback identified one `unknown_reference_output`: the `aws_lambda_function.role` reference targeted an `aws_iam_role` but did not name the valid `arn` output of type `aws_arn`. No raw generated proposal or customer payload was read or saved.
- The standalone admin pending-approvals endpoint returned HTTP 500 during post-release checks; the specific review and source-plan endpoints worked. No customer decision was present, and this endpoint error did not block the fresh request.
- PR #656 batches a deterministic normalizer for this exact typed edge and regression coverage.

## Teardown

- No teardown is needed; the hosted request failed before any saved plan or customer workload resource was created.

## Final boundary

- No customer plan was approved, applied, or destroyed; no customer workload resources were created.
- Do not read raw model output, customer payloads, credentials, signed URLs, saved-plan bytes, or Terraform state. Stop at the customer decision boundary if a later run produces a valid review-only plan.
