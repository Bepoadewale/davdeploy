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
- Required final-head CI, merged-main CI, protected release, fresh read-only preflight, and at most one v107 hosted request are pending.

## Observed result

- v106 run `0c4e2d5a-82b4-44a2-9e28-572edf9c22fb` failed terminally with `proposal_invalid` after five attempts. Safe feedback categories are recorded here and in ticket659; v106 will not be replayed.
- Pending v107 acceptance. No v107 hosted request has been sent.

## Teardown

- None required; no customer workload resources were created.

## Final boundary

No customer decision, approval, workload apply, or destroy is authorized. If the one v107 request yields a valid review-only artifact, inspect only safe summaries and stop at the customer decision boundary. Do not inspect or persist raw model output, customer payloads, credentials, signed URLs, saved-plan bytes, or Terraform state.
