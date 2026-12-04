# test656 — hosted Nova v104 acceptance evidence

Date: 2026-12-04 UTC

Execution type: hosted Nova plan-only acceptance; no customer AWS workload apply

Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project

Commit: v104 PR #656 head; protected merged-main release pending

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

- None. No v104 hosted request has been sent and no customer workload resources or saved plan were created.

## Commands executed

- `git diff --check` — passed.
- No local test suite or direct Bedrock probe. GitHub Actions run `47326882551` failed on an outdated IAM retry expectation, two v103 fixture values, and missing ticket headings; the fixes are in the next PR head.
- Final-head CI, protected release, fresh read-only preflight, and one v104 hosted plan-only request are pending.

## Observed result

- The v103 baseline failed terminally with `proposal_invalid` on an unknown typed output reference from `aws_iam_role` to a Lambda role argument; details are in `test654.md`.
- Pending v104 acceptance. No v104 hosted request has been sent.

## Teardown

- None required; this PR has not created customer workload resources.

## Final boundary

No customer decision, approval, workload apply, or destroy is authorized. If the one v104 request yields a valid review-only artifact, inspect only safe summaries and stop at the customer decision boundary. Do not inspect or persist raw model output, customer payloads, credentials, signed URLs, saved-plan bytes, or Terraform state.
