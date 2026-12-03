# test645 — Nova v94 hosted failure and one-candidate follow-up

Date: 2026-12-03 UTC  
Execution type: Hosted Nova plan-only generation; no AWS workload apply  
Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project  
Commit: Deployed backend `59db447fc4435bae38d8978e0753b59585039d30` (PR #644)  
AWS account: `654654474502`  
AWS region: `us-east-1`

## Commands executed

- Submitted one hosted plan-only request with a fresh revision and idempotency key.
- Ran read-only API, IAM, Bedrock profile, quota, and CloudWatch checks.

## Observed result

- Revision `06e2bb55-7760-497f-bd09-46c2022ae47b` was submitted with digest
  `0000592406b0c0ab957b4cce5ac893f2fbaa9831b0991a098ffa934054129505`,
  decision absent, and execution state `UNEXECUTED_APPROVAL_ONLY`.
- Exactly one v94 plan-only request was accepted as run
  `6125cf85-6645-40c5-92bf-42f7048e0e07` using idempotency key
  `nova-v94-d63aa110-d4a5-477e-9f1f-32e4c02b3d5b`. The run is terminal `FAILED`
  with safe error `NOVA_GENERATION_FAILED`, reported failure code
  `provider_unavailable`, prompt `terraform-nova2-contract-v93`, 2 attempts / 1
  retry, 13,303 input tokens, 3,383 output tokens, 47,363 ms, and cost
  unavailable.
- Safe feedback: `invalid_secret_reference_location` at
  `lambda_other_argument`, `unsupported_secret_output`, and
  `secret_consumer_binding_not_compiled` with
  `policy_placeholder_conflict`. The safe run detail had no
  `provider_error_category` and no proposal digest or artifact ID.
- No raw Nova response, Terraform plan/state bytes, or signed URL was accessed.
  No CodeBuild, artifact, saved plan, pricing result, policy result, customer
  approval, apply, or destroy was produced.

## Resources created

No AWS workload resources were created. The hosted run stopped before artifact generation.

## Read-only diagnosis

- The Bedrock system inference profile was `ACTIVE`, IAM simulation allowed both
  invoke actions, and the account quota was positive. The post-release control
  plane package matched all six active Lambda hashes and `/healthz` returned
  HTTP 200.
- Run-correlated Lambda log searches returned no events. Correct Bedrock
  CloudWatch metrics recorded 2 invocations, 13,303 input tokens, 3,383 output
  tokens, 23,681.5 ms average latency, and 40,367 estimated tokens-per-minute
  quota usage. `InvocationClientErrors`, `InvocationServerErrors`, and
  `InvocationThrottles` had no datapoints.
- This evidence suggests the generic `provider_unavailable` code may mask a
  malformed structured response or local generation deadline, rather than a
  classified AWS provider error. That is an inference; the raw provider/model
  response was not available and was not retrieved.

## Validation and next step

- No local test suite was run, per the owner's instruction. Required GitHub CI is
  the validation gate for PR #645.
- PR #645 batches truthful structured-response/deadline codes with narrowly
  scoped trusted compilation of the valid RDS managed-secret binding. The next
  hosted request is allowed only after PR merge, exact-SHA protected deployment,
  and a clean read-only preflight. Never replay this v94 run.

## Teardown

- No customer AWS resources were created; teardown is not applicable.
- The verified planning connection remains read-only: deployment permission is
  not granted, and the submitted revision remains undecided and unexecuted.

## Final boundary

No customer decision, approval, apply, or destroy occurred. The planning connection remains read-only.
