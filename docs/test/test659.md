# test659 — hosted Nova v107 acceptance evidence

Date: 2026-12-04 UTC

Execution type: hosted Nova plan-only acceptance; no customer AWS workload apply

Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project

Commit: v107 candidate PR #659; merged-main release pending

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

- None. No v107 hosted request has been sent and no customer workload resources or saved plan were created.

## Commands executed

- `git diff --check` after implementation — passed.
- No local test suite or direct Bedrock probe.
- Positive exact-edge, no-ARN-output, unrelated/malformed-edge, and sanitized-category regression coverage was added; tests are not run locally under the active Nova owner preference.
- CI run `47374093140` passed seven jobs; `cloud-contracts` failed before linting because TFLint's unauthenticated release metadata call hit the shared GitHub Actions runner API rate limit (HTTP 403). The workflow init now uses the built-in read-only GitHub token, consistent with TFLint guidance. All eight checks passed on implementation commit `59f2253f` in run `47375783892`. A final-head run is pending for this evidence update, followed by merged-main CI, protected release, fresh read-only preflight, and at most one v107 hosted request.

## Observed result

- v106 run `0c4e2d5a-82b4-44a2-9e28-572edf9c22fb` failed terminally with `proposal_invalid` after five attempts. Safe feedback categories are recorded here and in ticket659; v106 will not be replayed.
- Final-head CI run `47375783892` passed all eight checks on implementation commit `59f2253f`; the updated workflow authenticated TFLint's pinned plugin metadata request with the built-in read-only token.
- Pending v107 acceptance. No v107 hosted request has been sent.

## Teardown

- None required; no customer workload resources were created.

## Final boundary

No customer decision, approval, workload apply, or destroy is authorized. If the one v107 request yields a valid review-only artifact, inspect only safe summaries and stop at the customer decision boundary. Do not inspect or persist raw model output, customer payloads, credentials, signed URLs, saved-plan bytes, or Terraform state.
