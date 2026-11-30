# ticket600 — Repair Lambda names and API Gateway deployment references

PR: #600
Branch: `fix/nova-lambda-name-and-deployment-ref-600`

## Problem / goal

After PR #599's exact release, hosted v57 generation failed before
CodeBuild/Terraform on two separate fixed validation pairs: an unsafe
`aws_lambda_function.function_name`, and an undeclared `id` output on an
`aws_apigatewayv2_deployment` referenced by `aws_apigatewayv2_stage`. Add
field-specific literal-name guidance for Lambda and normalize only the exact
typed stage `deployment_id` -> deployment `id/resource_name` edge. Preserve
the original architecture, provider checks, execution policy, and all
customer requirements.

## Current repo state

- Backend main/control plane is PR #599 merge
  `c077efe7c432a364e6bf4d8672b343a290694b84`; protected plan `46400730105`
  and apply `46401617736` succeeded, database migrations completed,
  `/healthz` was HTTP 200, and six Lambda hashes matched the exact release ZIP.
- The source architecture plan remains
  `17caa57d-a5f1-4ab9-9f30-9eb1179789cb`, state `APPROVAL_REQUIRED`, with
  content digest
  `fd5fe3df754750cbb62ab06c4d41c125d0aa3c12bb7304917f5ed3905f272d14`.
- Two same-digest reviews from the v57 run remain submitted, with no decision:
  `30fd2d22-285f-48fc-82ba-7026d91a5a02` and
  `3cb3253d-f68f-49bd-be99-4fe95fd73ed4`.
- Run `87f16461-6acf-47a5-82ee-7c0592f4fca6` failed with safe
  `unsafe_resource_scope` for `aws_lambda_function.function_name`; it used
  prompt v57, 18,688 input tokens, 3,572 output tokens, 18,353 ms; cost
  unavailable.
- Run `47a7fada-cc21-4623-8558-2afe55b2f44a` failed with safe
  `unknown_reference_output` from `aws_apigatewayv2_deployment` to
  `aws_apigatewayv2_stage` using `resource_name`; it used prompt v57, 18,684
  input tokens, 4,641 output tokens, 23,159 ms; cost unavailable.
- Both failed before CodeBuild/Terraform; no proposal values, artifact, plan,
  or workload resources were retrieved or created. The second run was an
  accidental duplicate request after a delayed tool response. Preserve both
  audit records; do not retry them.

## Research / references used

- The repository's AWS provider lock pins `hashicorp/aws` 6.69.1. The provider
  exposes `aws_apigatewayv2_deployment.id` and makes stage `deployment_id`
  optional: [deployment resource](https://registry.terraform.io/providers/hashicorp/aws/6.69.1/docs/resources/apigatewayv2_deployment),
  [stage resource](https://registry.terraform.io/providers/hashicorp/aws/6.69.1/docs/resources/apigatewayv2_stage).
- The provider documents Lambda `arn` and `invoke_arn` outputs used by other
  resources: [Lambda function resource](https://registry.terraform.io/providers/hashicorp/aws/6.69.1/docs/resources/lambda_function).
- The initialized locked provider schema remains the runtime source of truth;
  guidance and normalization do not bypass schema or policy validation.

## Work planned for the PR

- Add a fixed `aws_lambda_function.function_name` repair message requiring one
  exact literal string and placing computed ARN references only on dependent
  resources.
- Normalize only a typed `aws_apigatewayv2_stage.deployment_id` reference to a
  declared `aws_apigatewayv2_deployment.id` output; fail closed on malformed,
  conflicting, duplicate, cross-type, and literal forms.
- Add fixed prompt guidance for the supported deployment reference and bump
  the prompt version to v58.
- Add normalizer, strict graph/compiler, generation guidance, and sanitized
  repair-feedback tests. Do not alter authorization, Terraform execution,
  policy, role scope, or control-plane configuration.
- After merge and exact protected release verification, create one new
  same-digest submitted revision and request one hosted v58 plan-only run.

## Acceptance criteria

- [ ] Lambda function `function_name` feedback explicitly requires a literal
      and does not propose a function-name output or reference in that field.
- [ ] Only the exact typed stage `deployment_id` reference to a declared API
      Gateway v2 deployment can be normalized to provider-computed `id`.
- [ ] Malformed, duplicate, sensitive/conflicting, literal, or cross-type
      references remain rejected; provider schema stays authoritative.
- [x] Focused tests (265 passed), full `make verify` (2,204 passed), Ruff,
      Actions configuration, OpenAPI, Compose syntax, docs conventions, and
      diff checks pass.
- [ ] Required CI/review and exact protected deployment/migration/health/hash
      checks pass.
- [ ] One fresh submitted, unapproved v58 plan-only result is recorded; no
      customer approval, apply, destroy, or GPU-readiness claim.

## Acceptance status

- [x] PR #599 release and both v57 failures reconciled; duplicate request
      disclosed and no infrastructure resources created.
- [ ] Implementation/local verification.
- [x] Final-head CI run `46405674769` passed all seven checks. Automated
      review on `f8b86e02af3947a4f7dd49824a5f592b8f5d42ac` found no issues;
      its initial P2 malformed-ID finding is fixed with regression coverage.
- [ ] Protected release verification.
- [ ] Hosted v58 plan-only result and next safe diagnostics.

## Tests / validation performed

Focused tests: 264 passed. Full `make verify`, docs conventions, diff checks,
PR CI/review, protected release, and hosted v58 plan-only result are pending.

## Evidence files produced

- `docs/test/test600.md` records the v57 failures and will record the v58
  result.
- `docs/test/test599.md` and `docs/tickets/ticket599.md` will be updated with
  exact PR #599 release and v57 evidence.

## Boundaries

- No local Compose stack. GitHub Actions hosts `local-e2e`.
- Keep raw model output, proposal values, Terraform plans/state, credentials,
  and signed artifact links out of output and evidence.
- No customer approval, workload apply/destroy, or GPU certification.
- Preserve every failed run/revision as audit evidence.

## Follow-up work

Continue from the next safe diagnostic. A plan must still prove the complete
API, private storage, database read/write, async processing, live regional
pricing, and enforced security/ownership policy before any customer decision
or workload apply.
