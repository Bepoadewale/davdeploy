# test657 — hosted Nova v105 acceptance evidence

Date: 2026-12-04 UTC

Execution type: hosted Nova plan-only acceptance; no customer AWS workload apply

Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project

Commit: v105 control-plane merge SHA `61b97f339a7f454b6b4ad1ac649c570d29f31062`

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

- None. No customer workload resources, saved plan, or artifact were created by the hosted request.

## Commands executed

- `git diff --check` after implementation — passed.
- No local test suite or direct Bedrock probe.
- The implementation adds one exact combination test and one unrelated-token negative test; tests are not run locally under the active Nova owner preference.
- Initial PR CI run `47341179943` failed the Python and local E2E jobs because the new negative test indexed optional guidance that was absent from two fixture entries; all other six jobs passed. Commit `8641a164` changes those assertions to `.get("guidance")`; no production-code change was needed for this CI finding.
- Corrected-head PR CI run `47342280780` passed all eight jobs: Python, local E2E, cloud contracts, policy, Terraform security, supply chain, secrets, and docs conventions. Python reported 2,328 passing tests; local E2E passed.
- Final-head PR CI run `47343426842` passed all eight jobs after the evidence update.
- Protected plan `47346888397` and apply `47347870014` succeeded for the exact merge SHA. All six Lambdas matched the exact KMS-encrypted release object; migrations completed.
- Fresh read-only preflight passed: profile ACTIVE, IAM simulation allowed both required Bedrock invocation actions, quota 2,000 requests/minute and 8,000,000 tokens/minute, API `/healthz` healthy, no recent API Lambda errors/throttles, and all prior runs terminal.

## Observed result

- v104 baseline run `ad26a69f-223b-450f-924b-f3bb1e957f88` failed terminally with `proposal_invalid` after five attempts. Sanitized feedback is recorded in `test656.md`.
- Exactly one v105 hosted request ran: `7852f9f3-42c8-4c2a-a57a-3d9acdb3a694`, idempotency key `nova-v105-61b97f33-8c5a9efb-7c16-4045-91be-7ec294905da2`. It failed terminally with `proposal_invalid` after five attempts/four retries, 58,818 ms, 72,697 input and 11,171 output tokens; cost unavailable. Prompt v105; no artifact or proposal hash.
- Safe feedback: `unknown_reference_output`, exact pair `aws_iam_role` target to `aws_iam_role_policy` consumer, reference category `resource_name`, declared output types `aws_arn`. The earlier secret-field, misplaced-secret, and missing-rationale findings did not recur. Follow-up is PR #658.

## Teardown

- None required; no customer workload resources were created.

## Final boundary

No customer decision, approval, workload apply, or destroy occurred. The terminal v105 run will not be replayed. Do not inspect or persist raw model output, customer payloads, credentials, signed URLs, saved-plan bytes, or Terraform state.
