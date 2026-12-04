# test657 — hosted Nova v105 acceptance evidence

Date: 2026-12-04 UTC

Execution type: hosted Nova plan-only acceptance; no customer AWS workload apply

Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project

Commit: v105 candidate PR #657; merged-main release pending

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

- None. No v105 hosted request has been sent and no customer workload resources or saved plan were created.

## Commands executed

- `git diff --check` after implementation — passed.
- No local test suite or direct Bedrock probe.
- The implementation adds one exact combination test and one unrelated-token negative test; tests are not run locally under the active Nova owner preference.
- Initial PR CI run `47341179943` failed the Python and local E2E jobs because the new negative test indexed optional guidance that was absent from two fixture entries; all other six jobs passed. Commit `8641a164` changes those assertions to `.get("guidance")`; no production-code change was needed for this CI finding.
- Corrected-head PR CI run `47342280780` passed all eight jobs: Python, local E2E, cloud contracts, policy, Terraform security, supply chain, secrets, and docs conventions. Python reported 2,328 passing tests; local E2E passed.
- Final-head PR CI run `47343426842` passed all eight jobs after the evidence update.
- Protected release, fresh read-only preflight, and at most one v105 hosted request remain pending.

## Observed result

- v104 baseline run `ad26a69f-223b-450f-924b-f3bb1e957f88` failed terminally with `proposal_invalid` after five attempts. Sanitized feedback is recorded in `test656.md`.
- Pending v105 acceptance. No v105 hosted request has been sent.

## Teardown

- None required; no customer workload resources were created.

## Final boundary

No customer decision, approval, workload apply, or destroy is authorized. If the one v105 request yields a valid review-only artifact, inspect only safe summaries and stop at the customer decision boundary. Do not inspect or persist raw model output, customer payloads, credentials, signed URLs, saved-plan bytes, or Terraform state.
