# ticket579 — Actionable Nova contract and credential feedback

PR: #579
Branch: `fix/nova-plan-feedback-579`

## Problem / goal

The deployed v37 hosted plan-only attempt failed before Terraform planning. Its
sanitized feedback showed a resource-type pattern mismatch and credential-like
input in an `aws_apigatewayv2_integration`, but provided no actionable fixed
resource-type guidance and classified the integration as a generic resource
argument. Improve bounded repair guidance without exposing generated keys or
values and without weakening validation or policy.

## Current repo state

- Backend main is `c8c07eb05d6174221cf60d7377c9ce7d41100628` (PR #578), and the
  same revision is deployed to the control plane.
- The hosted v37 run failed before Terraform planning; it produced no plan or
  artifact. The submitted customer revision remains unapproved and unchanged.
- AWS account `654654474502` was verified; the local Terraform monitor reports
  75 records and zero active mutations.

## Research / references used

- `GeneratedResource.resource_type` requires `^aws_[a-z0-9_]{2,120}$`.
- `terraform_generation.py` maps resource-type pattern errors to fixed
  guidance, sanitizes credential categories, and currently classifies all
  non-Lambda/non-RDS credential locations as `resource_argument`.
- The v37 hosted diagnostics identify only the safe resource type and
  credential category; no raw proposal or generated field/value was retrieved.

## Work planned for the PR

- Add fixed guidance for a resource-type pattern mismatch that explains the
  contract shape without echoing the rejected input or suggesting policy
  expansion.
- Add a fixed `api_gateway_integration_argument` credential-location category
  and guidance, derived only from the validated resource type in memory.
- Update the bounded Nova prompt and prompt version.
- Add repair/sanitization/redaction regressions; preserve all validators,
  provider/resource allowlists, credentials, approval gates, and execution
  behavior.

## Acceptance criteria

- [x] Resource-type pattern feedback gives exact safe format guidance and does
  not echo invalid values.
- [x] API Gateway integration credential feedback uses only the fixed category
  and guidance; generated field names and values remain absent.
- [x] Nova receives the new fixed feedback category and versioned prompt;
  trusted inputs and bounded repair limits remain unchanged.
- [x] Focused tests, full verification, and documentation conventions pass.
- [x] Automated review found no issues on head `48964443`; required GitHub CI
  run `46212848176` passed all seven checks, including GitHub-hosted `local-e2e`.
- [ ] After merge/deployment, one fresh same-digest unapproved hosted
  plan-only result is recorded.

## Acceptance status

Implementation is locally verified at `8dcdcdd8fb3c4242cf7e21e1e81e9e5b93f129ff`.
Focused suites passed 174 tests; full `make verify` passed 2,132 tests plus
Ruff, Actions configuration, OpenAPI, and Compose syntax; docs conventions and
diff checks pass. CI, review, release, and the v38 hosted plan-only attempt are
pending. No customer workload has been approved, applied, destroyed, or
certified.

## Tests / validation performed

See `docs/test/test579.md`.

## Evidence files produced

- `docs/test/test579.md`

## Boundaries

Do not retrieve or persist raw model proposals, generated field names/values,
plans, state, credentials, or signed URLs. Do not change policy, approve a
customer plan, or apply/destroy a customer workload.

## Follow-up work

Merge through the PR workflow, deploy the exact merge SHA through the protected
saved-plan release, verify it, then issue one fresh same-digest unapproved
plan-only request. If it produces an exact costed plan, stop and ask the user
for customer-plan approval.
