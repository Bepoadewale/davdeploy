# test660 — hosted Nova v108 acceptance evidence

Date: 2026-12-04 UTC

Execution type: hosted Nova plan-only acceptance; no customer AWS workload apply

Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project

Commit: `febbb28e19c319b1258fe27881a975c2f33a8ddd` (PR #660 exact code-and-evidence head)

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

- None as of this record. The v108 hosted request has not been sent and no customer workload resource or saved plan has been created.

## Commands executed

- `uv lock --check` — passed after updating the lock for the OpenTelemetry compatibility bounds.
- `git diff --check` — passed.
- No local test suite or direct Bedrock probe. Regression coverage runs through required GitHub Actions.
- v107 run `dd9b4b9d-86f1-4a9b-9359-eb08e293c066` was observed through the authenticated product API. It terminated `FAILED` / `NOVA_GENERATION_FAILED` / `proposal_invalid`, prompt `terraform-nova2-contract-v107`, five attempts and four retries, 72,870 input tokens, 12,979 output tokens, and 71,748 ms. Cost was unavailable.

## Observed result

- Initial PR CI run `47390120225` had five passes, including cloud contracts, and three failures: docs conventions required the `Commit:` marker (fixed in the current head); the Python suite had 2,342 passes and one unrelated FastAPI telemetry `get_logger` signature failure in the CORS test; local end-to-end smoke reported that the hosted executor did not become ready. Corrected-head run `47391435465` repeated the Python telemetry initialization failure (2,342 passed, 1 failed) and executor readiness timeout. Cloud contracts, policy, secrets, supply-chain, and Terraform security passed. The report check used the old PR body because the verification report was added after that run started. A third run `47393002235` passed docs conventions and cloud contracts but again failed the Python CORS test at FastAPI telemetry initialization and the executor readiness smoke. It resolved OpenTelemetry API/SDK/exporter 1.46.0 and instrumentation 0.67b0; the earlier successful run `47378512739` resolved 1.45.3 and 0.66b3. The dependency ceiling and lockfile were updated. Implementation-head run `47394841802` passed all eight checks: Python 2,343 passed, local end-to-end and cloud contracts passed, and telemetry resolved to OpenTelemetry 1.45.3 / instrumentation 0.66b3. Run `47396335548` passed all eight checks on `febbb28e19c319b1258fe27881a975c2f33a8ddd`: Python 2,343 passed, local end-to-end and cloud contracts passed, and telemetry resolved to OpenTelemetry 1.45.3 / instrumentation 0.66b3. This ticket refresh requires another exact-head run.

- v107 produced no artifact or proposal hash and performed no customer workload action.
- Safe feedback identified an unknown output on an `aws_iam_role` to `aws_iam_role_policy.arguments.role` edge, with `resource_name` reference type and declared output type `aws_arn`.
- The sanitizer omitted the two fixed role-name eligibility categories despite their computation before the error boundary. PR #660 carries only allowlisted category values to the hosted run record.
- The v108 hosted request is pending exact-head CI, merge, protected control-plane release, and read-only Bedrock/IAM/API preflight. At most one new plan-only request will be sent after those gates.

## Teardown

- None required. No customer workload resource was created.

## Final boundary

No customer decision, approval, workload apply, or destroy is authorized. If one fresh hosted request yields a valid review-only artifact, inspect only safe summaries and stop at the customer decision boundary. Do not inspect or persist raw model output, customer payloads, credentials, signed URLs, saved-plan bytes, or Terraform state.
