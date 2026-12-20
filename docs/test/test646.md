# test646 — Nova v94 hosted structured-response failure

Date: 2026-12-03 UTC
Execution type: Hosted Nova plan-only generation; no AWS workload apply
Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project
Commit: Deployed backend `49c56171de84b983b93cf55bf93bcfba9a4e37f9` (PR #645)
AWS account: `654654474502`
AWS region: `us-east-1`

## Commands executed

- Read-only AWS and authenticated API preflight for identity, source plan, customer connection, revision, active-run history, inference profile, IAM simulation, Nova quotas, runtime model configuration, and `/healthz`.
- Created and submitted one fresh review-only revision with the unchanged content digest, decision absent, and execution `UNEXECUTED_APPROVAL_ONLY`.
- Submitted exactly one v94 plan-only request with a fresh idempotency key.
- Read run status and value-free AWS/Bedrock CloudWatch metrics; no raw model output or payload logs were retrieved.

## Observed result

- Fresh revision: `6fb630cc-da61-4e39-955f-b2632476fbb7`; digest `0000592406b0c0ab957b4cce5ac893f2fbaa9831b0991a098ffa934054129505`; state `SUBMITTED`; decision `null`; execution `UNEXECUTED_APPROVAL_ONLY`. Its review summary remained scoped to the fitness-backend repository, account `654654474502`, and `us-east-1`.
- Exactly one request was accepted as run `ac109f86-13f9-4f5a-b4df-7fddd0e59aa0`, idempotency key `nova-v94-4896a982-4719-4778-84f2-e651ed61ae83`. It terminated `FAILED` with `NOVA_GENERATION_FAILED`, failure category `structured_response_invalid`, model `us.amazon.nova-2-lite-v1:0`, prompt v94, one attempt / zero retries, zero reported input/output tokens, 30,829 ms, and estimated cost unavailable.
- There is no proposal digest, artifact ID, CodeBuild, cost result, policy result, or Terraform plan. The run must not be retried.
- Bedrock metrics at 23:57 UTC showed one invocation and 30,829 ms average latency, with no input/output-token datapoints and no client-error, server-error, or throttle datapoints. This is consistent with a malformed structured response, but does not identify the exact failed field.
- The preflight was clean: inference profile `ACTIVE`; both Bedrock invocation actions allowed by IAM simulation; positive Nova 2 Lite cross-region quotas; worker active and configured with the expected model; no existing active plan run.

## Resources created

No AWS workload resources were created. The run stopped before proposal and artifact generation.

## Teardown

No teardown was required. The customer connection remains read-only and the review revision remains undecided and unexecuted.

## Final boundary

No customer decision, approval, apply, or destroy occurred. Raw model output, plan/state bytes, and signed URLs were not accessed. Stop at the customer decision boundary.
