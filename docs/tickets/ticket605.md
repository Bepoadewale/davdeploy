# ticket605 — normalize API Gateway route health targets

PR: #605
Branch: `fix/nova-api-gateway-route-health-605`

## Problem / goal

After prompt v61 deployment, one fresh hosted plan-only request failed
validation because Nova used a declared `aws_apigatewayv2_route` as the target
for an `http_response` health assertion. The assertion must probe the exposed
API stage. When the proposal already contains one exact, connected route and
stage for the assertion's method/path, deterministically retarget it to that
unique stage. Keep ambiguous or incomplete graphs invalid and give Nova fixed,
actionable feedback.

## Current repo state

- Main is `23debef0706f683bb5a31caa95943b4edb85cebe`, including merged PR #604.
- PR #604 deployed with protected plan/apply runs `46449293402` /
  `46450480336`; merged-main CI `46448222383` passed. Migrations passed,
  `/healthz` returned HTTP 200, and all six Lambda package hashes match the
  exact versioned release ZIP.
- Hosted run `e55ab3aa-8c95-4280-88ac-2870fb18be77` failed before
  CodeBuild/Terraform with prompt v61 and safe feedback
  `incompatible_health_target` / `http_response` / `aws_apigatewayv2_route`.
  No artifact or customer workload was created. Preserve this run; do not
  retry it.
- The unapproved same-digest review revision remains
  `2a1e1d42-314b-4f26-9eab-0b120ebc2dd7`.

## Research / references used

- `apps/api/src/davdeploy/nova_contract_generation.py` already retargets a
  Lambda-targeted HTTP assertion to a unique stage when an exact API, route,
  integration, method, and path graph is declared. Extend that normalization
  only for a route-targeted assertion with the same exact-graph checks.
- `apps/api/src/davdeploy/terraform_generation.py` maps incompatible assertion
  feedback using a fixed `(assertion_kind, observed_resource_type)` allowlist.
  Add fixed guidance for `http_response` plus `aws_apigatewayv2_route`; do not
  expose resource IDs, route values, or rejected proposal content.
- `tests/test_terraform_generation.py` covers the existing Lambda-to-stage
  normalization and fixed health-target feedback. Add exact and ambiguous
  route-target regressions.

## Work planned for the PR

- [x] Normalize route-targeted HTTP assertions only when one declared route
      matches the exact method/path, references an integration on that API, and
      one declared stage exposes the same API.
- [x] Keep zero/multiple matching stages, malformed references, wildcard
      routes, and duplicate matching route keys unchanged so strict validation
      rejects them.
- [x] Add bounded feedback for the exact incompatible pair; preserve method,
      path, assertion kind, requirements, and fail-closed behavior.
- [x] Add tests for unique normalization and ambiguous/incomplete graph
      rejection with safe feedback.
- [ ] Update `docs/test/test605.md`, preserving v61 hosted evidence and the
      correction that PR #603's plan had eight updates.
- [x] Focused tests (175), full `make verify` (2,207), docs conventions, and
      diff checks pass. Required CI and review are pending.
- [ ] After merge and exact protected deployment verification, submit one
      fresh same-digest unapproved revision and one v62 plan-only run.

## Acceptance criteria

- [ ] A unique, exact API route and stage maps `http_response` to the stage.
- [ ] Ambiguous or incomplete route/stage graphs do not get normalized.
- [ ] Feedback is fixed, pair-specific, and contains no resource IDs or values.
- [ ] Required local tests, CI and review pass.
- [ ] Exact merged release is verified; one new post-deployment v62 run is
      recorded without customer approval or workload execution.

## Acceptance status

- [x] Implementation and regression tests pass locally.
- [ ] Required PR CI passes and review is clean.
- [ ] PR merges through GitHub.
- [ ] Exact merged release is protected-plan/apply verified.
- [ ] One fresh hosted plan-only result is recorded; the review remains
      unapproved and no customer workload is applied.

## Tests / validation performed

- Focused tests: 175 passed across `test_terraform_generation.py` and
  `test_generated_deployment_contract.py`.
- Full `make verify`: 2,207 passed; Ruff, Actions configuration, OpenAPI, and
  Compose syntax checks passed.
- Documentation conventions and `git diff --check`: passed.
- Automated review caught duplicate exact API route ambiguity; normalization
  now counts all same-API exact routes before selecting a target. Regression
  test and full verification passed again.
- Required GitHub CI and code review: pending.

## Evidence files produced

- `docs/test/test605.md` records the trigger, implementation, validation,
  deployment, and hosted v62 result.
- `docs/test/test603.md` and `docs/test/test604.md` retain prior hosted evidence
  and corrected deployment counts.

## Boundaries

- Do not retrieve raw Nova output, customer source contents, saved-plan bytes,
  Terraform state, credentials, or signed artifact URLs.
- Keep the review revision unapproved. Do not apply, destroy, or claim a
  customer workload. Do not broaden health assertion compatibility or weaken
  customer health requirements.
- GPU readiness and lifecycle certification remain unproven.

## Follow-up work

The first valid inspectable hosted saved plan, customer approval/apply, real
application behavior, update/recovery/destroy/absence, GPU scenario, and finite
capability-matrix gates remain incomplete.
