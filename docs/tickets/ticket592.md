# ticket592 — Derive the provider-backed API Gateway ID output

PR: #592
Branch: `fix/nova-api-id-output-normalization-592`

## Problem / goal

The deployed v49 hosted plan-only request failed after one bounded repair with
`unknown_reference_output` for an API Gateway v2 `api_id` reference. The
proposal used the correct `id` / `resource_name` reference, but did not declare
the corresponding output on the existing API resource. Repeated prompt guidance
has not made the hosted model reliably add this contract field. Add a narrow,
deterministic normalization for this exact provider-backed output, while keeping
strict typed-contract and pinned-provider-schema checks authoritative.

## Current repo state

- Main and deployed release: `38fa0450a906f0778b62625f594e98ebe46d21b2` (PR #591).
- Protected apply `46335525689` succeeded; DB migrations passed, health is OK,
and all six Lambda package hashes match the exact merged-SHA artifact.
- Hosted v49 run `151c5d9b-8ceb-47b7-b886-1454c8d4b07d` failed before
  CodeBuild/Terraform with `unknown_reference_output`; safe categories identify
  API target and API consumer, `resource_name` reference, and no declared
  matching output. It used two attempts/one repair; no artifact or workload
  resources were created.
- The review revision is `2a344595-688f-43c6-805f-eaa3b3524929`, digest
  `fd5fe3df754750cbb62ab06c4d41c125d0aa3c12bb7304917f5ed3905f272d14`; it is
  submitted, has no decision, and remains `UNEXECUTED_APPROVAL_ONLY`.
- The architecture estimate is fixture-based (`aws-v1-fixture-2026-10`), not
  live regional pricing. Its selected architecture currently omits the required
  S3, relational database, and queue resources; this remains a separate
  acceptance gap and must not be called a valid customer plan.

## Research / references used

- `nova_contract_generation.py` already performs a narrowly bounded
  provider-specific normalization for the RDS managed-secret output; use the
  same fail-closed pattern.
- `generated_provider_validation.py` verifies each declared output and
  reference against the pinned AWS provider schema, including computed status,
  sensitivity, and value type.
- Terraform AWS provider schema for `aws_apigatewayv2_api` exposes computed `id`;
  its string value is typed as `resource_name` for `api_id` references.

## Work planned for the PR

- Add a deterministic normalizer that declares `id/resource_name` only when a
  typed `api_id` reference already targets an existing `aws_apigatewayv2_api`
  resource and names that exact `id` output/type.
- Do not rewrite resource IDs, reference targets, other references, declared
  outputs, or arbitrary fields. Change only an undeclared API `api_id` reference
  to the schema-backed `id` output. Ambiguous, malformed, mismatched, and
  unsupported cases remain untouched and fail existing strict validation.
- Add positive and negative tests, run focused/full verification and document
  the hosted v50 attempt after merge/deployment.

## Acceptance criteria

- [x] Exact API Gateway `api_id` references gain only the schema-backed
  `id/resource_name` declaration when missing.
- [x] All unrelated, mismatched, ambiguous, malformed, and non-API references
  remain unchanged and fail closed where invalid.
- [x] Pinned provider-schema validation still confirms the computed output path,
  sensitivity, and type before a plan can be produced.
- [x] Generation versioning and tests accurately identify the changed behavior
  as v50.
- [x] Focused tests, full verification, and documentation checks pass.
- [ ] Final-head CI and review pass.
- [ ] A fresh post-deployment plan-only run is recorded; no customer approval or
  apply occurs in this PR.

## Acceptance status

- [x] Narrow normalization and negative cases are implemented; focused and full local verification pass.
- [x] Implementation-head CI `46338202731` passed all seven checks on
  `1b29f291bef14da9ba3a56c968169df4e7da323e`.
- [ ] Final-head CI/review and protected v50 deployment are verified.
- [ ] Hosted v50 plan-only outcome is recorded.

## Tests / validation performed

- Focused generation/plan-run/review tests: 195 passed.
- Full `make verify`: 2,156 passed; Ruff, Actions configuration, OpenAPI, and Compose syntax passed.
- Docs conventions and `git diff --check`: passed.
- Hosted v49 diagnostics recorded in `docs/test/test592.md`.

## Evidence files produced

- `docs/test/test592.md` — hosted v49 failure and PR validation evidence.

## Boundaries

- Do not relax provider schema, graph, plan-access, policy, account, ownership,
  approval, IAM, or execution checks.
- Do not mutate customer infrastructure or approve the submitted review.
- After a valid exact costed plan exists, present it to the user before any
  approval or workload apply.
- The architecture omission and fixture-price estimate remain separate blockers
  even if v50 can generate a syntactically valid Terraform plan.

## Follow-up work

- Complete full verification, docs checks, current-head CI and review.
- Deploy the merged v50 release through the protected saved-plan workflow, then
  run one fresh unapproved plan-only request and continue with the earliest
  unmet architecture, pricing, or generated-plan blocker.
