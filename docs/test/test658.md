# test658 — hosted Nova v106 acceptance evidence

Date: 2026-12-04 UTC

Execution type: hosted Nova plan-only acceptance; no customer AWS workload apply

Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project

Commit: v106 candidate PR #658; merged-main release pending

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

- None. No v106 hosted request has been sent and no customer workload resources or saved plan were created.

## Commands executed

- `git diff --check` after implementation — passed.
- No local test suite or direct Bedrock probe.
- Positive exact-edge, negative unrelated/malformed-edge, and sanitized-category regression coverage was added; tests are not run locally under the active Nova owner preference.
- GitHub Actions code-head run `47361573603` passed all eight jobs. Python reported 2,342 passing tests and one Starlette/httpx deprecation warning; local E2E and cloud contracts passed. `pip-audit` found no known vulnerabilities and noted the local `davdeploy` package is not on PyPI.
- Final updated-head status is recorded in the PR verification report. Merged-main CI, protected release, fresh read-only preflight, and at most one v106 hosted request remain pending.

## Observed result

- v105 run `7852f9f3-42c8-4c2a-a57a-3d9acdb3a694` failed terminally with `proposal_invalid` after five attempts. Safe feedback is recorded in `test657.md`; v105 will not be replayed.
- Pending v106 acceptance. No v106 hosted request has been sent.
- Unverified: v106 hosted artifact generation; final docs-updated PR head and merged-main checks; release and hosted preflight.

## Teardown

- None required; no customer workload resources were created.

## Final boundary

No customer decision, approval, workload apply, or destroy is authorized. If the one v106 request yields a valid review-only artifact, inspect only safe summaries and stop at the customer decision boundary. Do not inspect or persist raw model output, customer payloads, credentials, signed URLs, saved-plan bytes, or Terraform state.
