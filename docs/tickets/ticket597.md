# ticket597 — Safely normalize Lambda HTTP health targets

PR: #597
Branch: `fix/nova-http-target-normalization-597`

## Problem / goal

The first hosted plan-only run after deploying prompt v54 failed during Nova
proposal generation. Its sanitized feedback says an `http_response` assertion
targets `aws_lambda_function`. Similar prompt guidance already failed in prior
deployed prompt versions. Add a deterministic correction only when the same
proposal contains exactly one typed, complete API Gateway v2 graph that routes
the assertion's exact method and path to that Lambda. Keep the HTTP assertion
and fail closed for missing or ambiguous graphs.

## Current repo state

- Backend `main` and deployed control plane are PR #596 merge
  `0b196e570ff2909f9aa8a78c4c2657219542db0f`. Protected apply run
  `46375137195` succeeded. `/healthz` returned HTTP 200; all six Lambda
  package hashes matched the exact merged-SHA release artifact in AWS account
  `654654474502`, region `us-east-1`.
- Hosted synthetic source plan `17caa57d-a5f1-4ab9-9f30-9eb1179789cb` remains
  unapproved. Fresh revision `63ec3ba2-8602-448f-b6e9-2f77acba58b9` has the
  established digest, is submitted, has `decision=null`, and remains
  `UNEXECUTED_APPROVAL_ONLY`.
- Hosted v54 run `beafa610-b936-4b41-a04d-3819e2653659` failed as
  `NOVA_GENERATION_FAILED` / `proposal_invalid` after two attempts and one
  bounded repair. Sanitized feedback identifies
  `health_assertions[*].target_resource_id`, issue
  `incompatible_health_target`, assertion `http_response`, and observed type
  `aws_lambda_function`. Prompt `terraform-nova2-contract-v54`, 18,437 input
  tokens, 2,938 output tokens, 13,996 ms; estimated model cost unavailable.
  No CodeBuild, Terraform plan, artifact, or workload resources were created.
- Architecture and commercial gaps remain independent: the source plan does
  not establish required private storage, relational write/read, async work, or
  live regional pricing. No customer plan approval, apply, or certification is
  authorized by this package.

## Research / references used

- Existing normalizers in `nova_contract_generation.py` make only narrow,
  deterministic repairs grounded in already declared resource identities.
- The HTTP assertion validator correctly rejects Lambda as a direct target.
  API Gateway v2 is a compatible target only when the proposal's declared
  stage, exact method/path route, integration, and Lambda form one unambiguous
  typed graph.
- The repair must not add resources, invent IDs, alter assertion kind/path/
  method, or claim a health check ran. The existing strict contract and
  provider-schema validation remain authoritative.
- AWS documents API Gateway HTTP route priority: exact method/path routes take
  precedence, greedy method routes follow, and `$default` is the fallback.
  This repair accepts only an exact method/path route; it does not use `ANY`,
  wildcard, or fallback routes.
- Reference: [Create routes for HTTP APIs in API Gateway](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-develop-routes.html).

## Work planned for the PR

Implement the bounded graph-based normalizer and tests described below. Run
the focused/full validations, required GitHub CI/review, protected release,
and one fresh unapproved hosted plan-only attempt. Do not approve or apply the
synthetic customer plan.

## Acceptance criteria

- [x] Normalize only a direct Lambda HTTP target to the unique declared stage
      whose API is shared by a typed integration to that Lambda and a typed
      route matching the assertion's method and path.
- [x] Require unique resource IDs, correctly typed references, and matching
      declared outputs for every graph edge. Leave missing, malformed,
      unsupported, or ambiguous graphs untouched for strict rejection.
- [x] Preserve every other proposal field and the original customer health
      requirement. Do not add resources, relax policy, or authorize execution.
- [x] Add positive, ambiguity, route-precedence, mismatch, malformed-reference,
      and no-stage tests plus generation integration coverage.
- [x] Bump prompt telemetry to v55 and retain the existing bounded Nova repair.
- [x] Focused tests, full `make verify`, docs conventions, and diff checks pass.
- [x] Corrected source commit
      `dcb34e1093ca1d04a16e0a868603f8f6275971d6` passes all seven GitHub
      Actions checks in run `46381559774`.
- [x] Follow-up review of the corrected source found no major issues; the
      API Gateway precedence thread is resolved.
- [x] Protected exact-SHA deployment and release identity pass; one fresh
      unapproved v55 plan-only result is recorded. Its next failure is tracked
      as a separate dependency-ready repair in PR #598.
- [x] Keep the generated plan unapproved and unapplied; do not claim workload
      lifecycle or GPU certification.

## Acceptance status

- [x] Hosted v54 failure reconciled and recorded without exposing proposal
      values.
- [x] Deterministic repair is restricted to the exact declared typed API
      Gateway v2 graph.
- [x] Focused tests: 200 passed; full `make verify`: 2,181 passed; Ruff,
      configuration, OpenAPI, Compose syntax, docs conventions, and diff checks
      pass.
- [x] Automated review's `ANY`-route precedence finding is addressed by
      accepting exact method/path routes only; follow-up review found no major
      issues and the thread is resolved.
- [x] Corrected source commit CI passes all seven checks.
- [x] Exact protected deployment is verified and a fresh unapproved v55
      plan-only result is recorded; its independent API-reference failure is
      tracked in PR #598.
- [x] No customer plan is approved or applied by this PR.

## Tests / validation performed

- Focused generation, review, run and normalization suites: 200 passed; one
  existing Starlette/httpx deprecation warning.
- Full `make verify`: 2,181 tests passed; Ruff, Actions configuration,
  OpenAPI snapshot, and Compose configuration passed. Compose was parsed only;
  no containers were started.
- `GITHUB_PR_NUMBER=597 python3 scripts/check_doc_conventions.py` and
  `git diff --check`: passed.
- PR #597 CI runs `46379512861` and `46380212864` passed all seven checks on
  prior heads; corrected source commit
  `dcb34e1093ca1d04a16e0a868603f8f6275971d6` passed all seven checks in
  `46381559774`.
- Follow-up review of the corrected source found no major issues. Protected
  deployment and hosted v55 plan-only result are recorded below.

## Post-merge outcome (recorded by PR #598)

- PR #597 merged as `8ff05ff7f47fbd1f52e4ba7d14ed51f2058e59e3`; merged-main CI
  `46383372702` passed all seven checks. Protected plan `46384104769` and
  exact saved-plan apply `46385245738` succeeded. Migrations completed,
  `/healthz` returned HTTP 200, and all six Lambda package hashes matched the
  exact merge-SHA artifact.
- Fresh unapproved v55 plan-only run `eee6a802-2383-49f5-be4e-e27fa40ef409`
  failed before CodeBuild/Terraform with `unknown_reference_output` on a typed
  API Gateway route-to-integration reference. No artifact or workload
  resource was created. The safe failure is recorded in `docs/test/test598.md`
  and is the starting point for PR #598.

## Evidence files produced

- `docs/test/test597.md` records the deployed v54 failure and will track the
  v55 verification result.

## Boundaries

- No local Compose stack, customer approval/apply/destroy, or control-plane
  mutation outside the protected release workflow.
- Preserve hosted audit records, the protected root-checkout artifacts, and
  unrelated draft PR #519.
- After this diagnostic repair, inspect any saved plan against actual
  architecture, live pricing, account/region, ownership, cost and security
  policy. The first shared hosted lifecycle milestone still requires a valid
  composed application plan and exact customer authorization.

## Follow-up work

- Use the next hosted generation result to select the next dependency-ready
  correction. A generated plan must still pass independent composition,
  pricing, security, and ownership review before approval.
