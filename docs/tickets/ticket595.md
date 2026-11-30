# ticket595 — Diagnose exact API Gateway reference families

PR: #595
Branch: `fix/nova-api-gateway-version-feedback-595`

## Problem / goal

The hosted v52 Nova plan-only request failed before Terraform with an
`unknown_reference_output` error between API resources. The existing
normalizer handles only the API Gateway v2 `api_id` reference, while the safe
feedback collapses API Gateway resource types into a generic `api` category.
Make diagnostics identify only fixed, provider resource-type names and apply
API Gateway v2 repair guidance only to the exact supported resource/field
pair. Keep existing normalization and strict output/reference validation
unchanged for all unsupported or ambiguous shapes.

## Current repo state

- Main and deployed source is PR #594 merge
  `dac610c1506ea8cb2863299711b1c14e74cc3150`. The protected exact-SHA apply
  `46361873213` succeeded; migrations and health passed; all six Lambda
  packages match the versioned release artifact.
- Fresh unapproved v52 revision
  `fe9c6f6b-f3ef-46c7-90df-13d4d196f95b` retained the same source digest
  `fd5fe3df754750cbb62ab06c4d41c125d0aa3c12bb7304917f5ed3905f272d14`.
  Plan-only run `3551d0c2-786a-44d8-99f8-83e06e5a4265` failed before
  CodeBuild/Terraform with `NOVA_GENERATION_FAILED`, prompt v52, two attempts,
  18,565 input tokens and 2,962 output tokens; cost was unavailable. Its
  sanitized diagnostic is `unknown_reference_output`, target/consumer family
  `api`, reference type `resource_name`. It produced no artifact, plan,
  approval, apply, or customer resources.
- The source architecture still omits required private storage, relational
  data, and asynchronous work and uses fixture pricing. These remain unmet
  acceptance gaps independent of this PR.

## Research / references used

- `nova_contract_generation.py` currently normalizes only the exact
  `aws_apigatewayv2_api` target and selected v2 consumer `api_id` fields.
- `terraform_generation.py` emits generic `api` categories in bounded
  unknown-output diagnostics and assigns v2 guidance to all API-to-API pairs.
- The initialized AWS provider schema and Terraform resource contract remain
  authoritative for whether a computed `id` can be exposed as a
  `resource_name` output and consumed by a particular argument.

## Work planned for the PR

- Add bounded exact resource-type diagnostics for safe API Gateway
  `unknown_reference_output` cases; never include generated IDs, names,
  arguments, or model text.
- Apply the existing v2 identifier normalization and guidance only to the
  exact `aws_apigatewayv2_api` target, supported consumer type, and `api_id`
  field. Do not expand normalization without provider-schema evidence.
- Add regression tests for exact v2 guidance, other API resource targets,
  malformed diagnostics, and unchanged fail-closed behavior.
- Preserve the architecture and policy constraints; do not approve/apply a
  customer plan. After protected deployment, submit one fresh unapproved
  plan-only revision and record the safe result.

## Acceptance criteria

- [x] Safe diagnostics distinguish exact known API Gateway resource types
  without returning customer-generated values.
- [x] Existing provider-schema-verified v2 identifier normalization is limited
  to its exact target, consumer, and argument pair.
- [x] Unsupported, malformed, ambiguous, or incompatible graphs remain
  rejected by strict validation.
- [x] Focused tests, full `make verify`, docs conventions, and diff checks pass.
- [x] Implementation commit `044cc2d` passes all seven PR CI checks and
  automated review reports no major findings.
- [ ] Exact merged-SHA deployment is verified; one fresh unapproved hosted
  v53 plan-only result is recorded.
- [ ] No customer workload is approved, applied, or certified by this package.

## Boundaries

No local Compose stack. No control-plane mutation outside the protected
release workflow. No customer approval, apply, or destroy. Preserve audit
records and all protected local files.

## Acceptance status

- [x] Implementation and local validation complete.
- [ ] Final-head CI and review pass.
- [ ] Protected deployment and exact release identity verified.
- [ ] Fresh hosted v53 plan-only result recorded.

## Tests / validation performed

- Focused API Gateway feedback tests: 6 passed after correcting the run-record
  sanitizer allowlist.
- Focused generation/run/review suites: 198 passed, one existing Starlette
  deprecation warning.
- Full `make verify`: 2,171 passed; Ruff, Actions configuration, OpenAPI, and
  Compose configuration passed. No Compose services were started.
- Documentation conventions and `git diff --check`: passed.
- Implementation commit `044cc2d4245d38397cf0ad63431f034cc88cd8e8` passed all
  seven checks in CI run `46364588700`; Codex review reported no major issues.

## Evidence files produced

- `docs/tickets/ticket595.md` (this scope and acceptance record).
- Hosted v52 safe failure evidence is in the private local goal ledger.

## Follow-up work

- Resolve the valid composed plan gate, then prove the hosted generic lifecycle
  before GPU scenario certification.
