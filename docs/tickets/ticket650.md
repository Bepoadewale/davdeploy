# ticket650 — Nova Lambda invoke output for API Gateway v2

Branch: `fix/nova-v99-lambda-invoke-output-650`

PR: https://github.com/Bepoadewale/davdeploy/pull/650

## Problem / goal

The single v98 hosted plan-only run `3a95b613-0421-4107-b3dd-c910ac286c33` failed with safe validation feedback `unknown_reference_output`. The target was an `aws_lambda_function`; the consumer was an `aws_apigatewayv2_integration`; the reference value type was `aws_arn`. The target declared no outputs. The generic repair guidance required provider-schema confirmation but did not identify the precise Lambda output used by API Gateway v2.

Add narrowly scoped, schema-checked guidance for this exact graph edge: declare the existing Lambda's computed `invoke_arn` output as `aws_arn`, then use that declared output in the integration's existing `integration_uri` reference. Keep all resource IDs, architecture, and customer requirements unchanged. If provider-schema validation rejects the output, fail closed.

## Current repo state

- Main/deployed control-plane SHA: `dcef67b54d45d315344197b3479549f475dcf604` (v98).
- Protected control-plane apply `47263589215` succeeded for plan `47262793331`; migrations completed and all six Lambdas match the v98 package.
- v98 hosted run `3a95b613-0421-4107-b3dd-c910ac286c33` is terminal `FAILED` / `proposal_invalid`; no artifact or Terraform plan was produced. It must not be replayed.
- Owner instruction: do not run local test suites for the active Nova hosted goal. Required GitHub CI and the authorized hosted gate are the validation path.

## Research / references used

- Sanitized diagnostics for hosted run `3a95b613-0421-4107-b3dd-c910ac286c33`; no raw model output was accessed.
- `apps/api/src/davdeploy/terraform_generation.py`: typed output validation, unknown-reference feedback, and prompt identity.
- `apps/api/src/davdeploy/generated_provider_validation.py`: initialized provider schema checks computed output paths and reference types.
- [Terraform AWS provider: Lambda function outputs](https://registry.terraform.io/providers/hashicorp/aws/6.26.0/docs/resources/lambda_function) documents `invoke_arn` for API Gateway invocation.
- [Terraform AWS provider: API Gateway v2 integration](https://registry.terraform.io/providers/hashicorp/aws/6.26.0/docs/resources/apigatewayv2_integration) uses `aws_lambda_function.example.invoke_arn` for `integration_uri`.

## Work planned for the PR

- [x] Add a bounded feedback category for the exact Lambda `invoke_arn` → API Gateway v2 `integration_uri` edge.
- [x] Add high-priority guidance for only `aws_lambda_function` → `aws_apigatewayv2_integration`, `aws_arn`, and the classified integration URI field.
- [x] Require `outputs: [{name: "invoke_arn", value_type: "aws_arn"}]` on the existing Lambda and an exact typed reference from the existing integration; keep provider-schema validation authoritative.
- [x] Advance the Nova prompt contract to v99 and add regression coverage for repair plus nonmatching fields and value-free diagnostics.
- [x] Record the v98 preflight and hosted failure in `docs/test/test650.md`.
- [x] Use required GitHub CI only; run no local tests.
- [ ] After merge and protected exact-SHA release, run read-only preflight and at most one fresh v99 hosted plan-only request.

## Acceptance criteria

- The exact diagnosed Lambda/API Gateway v2 pair receives bounded, value-free guidance to use provider-confirmed `invoke_arn` as `aws_arn`. — Implemented; CI passed
- Other resource pairs and reference fields do not receive the special repair. — Implemented; CI passed
- Provider-schema validation remains authoritative and rejects unsupported output paths. — Existing validator remains unchanged; CI passed
- Prompt identity advances to v99 and GitHub CI passes on the final head. — CI run `47269659924` passed all seven jobs on `12edffda458aa6e4809fa59ff4617a5bc3439ad2`
- One fresh v99 hosted plan-only request follows merged CI, protected deployment, and clean read-only preflight. — Pending
- No local test suite runs. No customer plan approval, apply, or destroy occurs. — Required boundary

## Tests / validation performed

- `docs/test/test650.md` records the v98 preflight and terminal hosted result.
- GitHub CI run `47268954280` on initial implementation head `52859c7d` found the missing required ticket heading, two stale v98 fixture expectations, a test ID changed by normalization, and a wrong-field regression case that activated credential validation. These findings are corrected in the current candidate.
- Final-head GitHub CI run `47269659924` passed docs-conventions, cloud-contracts, local-e2e, policy, Python, secrets, and supply-chain on `12edffda458aa6e4809fa59ff4617a5bc3439ad2`.
- No local tests have been run. Required PR checks are pending.

## Evidence files produced

- `docs/test/test650.md` records the v98 release, preflight, and hosted run.
- Sanitized diagnostics are documented in this ticket and the evidence file; raw model output was not accessed.

## Acceptance status

- v99 implementation and regression coverage are in place; final-head GitHub CI run `47269659924` passed 7/7.
- The v99 hosted acceptance gate remains pending merge, protected deployment, and clean preflight.
- Customer approval/apply/destroy boundaries remain unchanged.

## Boundaries

This is plan-only acceptance. Do not approve, apply, or destroy the customer workload. Stop at the customer decision boundary if a valid proposal/artifact is produced. Never inspect or persist raw Nova output, credentials, signed URLs, or saved-plan/state bytes.

## Follow-up work

- Merge only after current-head GitHub CI and review findings are clear.
- Release only through the protected exact-SHA control-plane plan/apply workflows after reviewing the sanitized saved-plan summary.
- Submit no more than one fresh v99 hosted request after clean preflight; do not replay terminal failures.
