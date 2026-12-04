# test660 — hosted Nova v108 acceptance evidence

Date: 2026-12-04 UTC

Execution type: hosted Nova plan-only acceptance; no customer AWS workload apply

Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project

Commit: `e77f92c35d72e129d093211a5c96747d575b7764` (PR #660 candidate)

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

- None as of this record. The v108 hosted request has not been sent and no customer workload resource or saved plan has been created.

## Commands executed

- `git diff --check` — pending.
- No local test suite or direct Bedrock probe. Regression coverage runs through required GitHub Actions.
- v107 run `dd9b4b9d-86f1-4a9b-9359-eb08e293c066` was observed through the authenticated product API. It terminated `FAILED` / `NOVA_GENERATION_FAILED` / `proposal_invalid`, prompt `terraform-nova2-contract-v107`, five attempts and four retries, 72,870 input tokens, 12,979 output tokens, and 71,748 ms. Cost was unavailable.

## Observed result

- Initial PR CI run `47390120225` had five passes, including cloud contracts, and three failures: docs conventions required the `Commit:` marker (fixed in the current head); the Python suite had 2,342 passes and one unrelated FastAPI telemetry `get_logger` signature failure in the CORS test; local end-to-end smoke reported that the hosted executor did not become ready. Corrected-head run `47391435465` repeated the Python telemetry initialization failure (2,342 passed, 1 failed) and executor readiness timeout. Cloud contracts, policy, secrets, supply-chain, and Terraform security passed. The report check used the old PR body because the verification report was added after that run started. The current PR description includes the required report; a fresh final-head run is pending.

- v107 produced no artifact or proposal hash and performed no customer workload action.
- Safe feedback identified an unknown output on an `aws_iam_role` to `aws_iam_role_policy.arguments.role` edge, with `resource_name` reference type and declared output type `aws_arn`.
- The sanitizer omitted the two fixed role-name eligibility categories despite their computation before the error boundary. PR #660 carries only allowlisted category values to the hosted run record.
- The v108 hosted request is pending exact-head CI, merge, protected control-plane release, and read-only Bedrock/IAM/API preflight. At most one new plan-only request will be sent after those gates.

## Teardown

- None required. No customer workload resource was created.

## Final boundary

No customer decision, approval, workload apply, or destroy is authorized. If one fresh hosted request yields a valid review-only artifact, inspect only safe summaries and stop at the customer decision boundary. Do not inspect or persist raw model output, customer payloads, credentials, signed URLs, saved-plan bytes, or Terraform state.
