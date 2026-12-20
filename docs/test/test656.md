# test656 — hosted Nova v104 acceptance evidence

Date: 2026-12-04 UTC

Execution type: hosted Nova plan-only acceptance; no customer AWS workload apply

Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project

Commit: v104 control-plane merge SHA `3d699a8190562553d71f96cb77f47d9072cbf826`

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

- None. No v104 hosted request has been sent and no customer workload resources or saved plan were created.

## Commands executed

- `git diff --check` — passed.
- No local test suite or direct Bedrock probe. GitHub Actions run `47326882551` failed on an outdated IAM retry expectation, two v103 fixture values, and missing ticket headings; the fixes are in the next PR head.
- PR CI run `47328423366` passed all eight checks on head `d62b1753`; merged-main run `47328023004` passed all eight checks for quality-gates merge SHA `9d8c1cc7`.
- Protected release, fresh read-only preflight, and one v104 hosted plan-only request remain pending.

## Observed result

- The v103 baseline failed terminally with `proposal_invalid` on an unknown typed output reference from `aws_iam_role` to a Lambda role argument; details are in `test654.md`.
- The v104 PR checks passed on head `d62b1753`. No v104 hosted request has been sent; protected release and preflight remain outstanding.

## Teardown

- None required; this PR has not created customer workload resources.

## Final boundary

No customer decision, approval, workload apply, or destroy is authorized. If the one v104 request yields a valid review-only artifact, inspect only safe summaries and stop at the customer decision boundary. Do not inspect or persist raw model output, customer payloads, credentials, signed URLs, saved-plan bytes, or Terraform state.
