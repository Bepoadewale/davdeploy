# ticket650 — Nova Lambda invoke output for API Gateway v2

Branch: `fix/nova-v99-lambda-invoke-output-650`

PR: https://github.com/Bepoadewale/davdeploy/pull/650

## Problem / goal

The single v98 hosted plan-only run `3a95b613-0421-4107-b3dd-c910ac286c33` failed with safe validation feedback `unknown_reference_output`. The target was an `aws_lambda_function`; the consumer was an `aws_apigatewayv2_integration`; the reference value type was `aws_arn`. The target declared no outputs. The generic repair guidance required provider-schema confirmation but did not identify the precise Lambda output used by API Gateway v2.

Add narrowly scoped, schema-checked guidance for this exact graph edge: declare the existing Lambda's computed `invoke_arn` output as `aws_arn`, then use that declared output in the integration's existing `integration_uri` reference. Keep all resource IDs, architecture, and customer requirements unchanged. If provider-schema validation rejects the output, fail closed.

## Current repo state

- Main/deployed control-plane SHA: `8ccdcb3f7ee9ac9a02a260c5c59faf9be4dcd2e3` (v99).
- Protected control-plane apply `47272815492` succeeded for plan `47272009327`; migrations completed and all six Lambdas match the v99 package.
- v98 hosted run `3a95b613-0421-4107-b3dd-c910ac286c33` and v99 hosted run `2feb0058-a08e-452b-b0a6-666aa3441346` are terminal failures with no artifact or Terraform plan. Neither may be replayed.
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
- [x] After merge and protected exact-SHA release, run read-only preflight and one fresh v99 hosted plan-only request; it failed with no artifact and is documented in `docs/test/test650.md`.

## Acceptance criteria

- The exact diagnosed Lambda/API Gateway v2 pair receives bounded, value-free guidance to use provider-confirmed `invoke_arn` as `aws_arn`. — Implemented; CI passed
- Other resource pairs and reference fields do not receive the special repair. — Implemented; CI passed
- Provider-schema validation remains authoritative and rejects unsupported output paths. — Existing validator remains unchanged; CI passed
- Prompt identity advances to v99 and GitHub CI passes on the final head. — CI run `47269659924` passed all seven jobs on `12edffda458aa6e4809fa59ff4617a5bc3439ad2`
- One fresh v99 hosted plan-only request followed merged CI, protected deployment, and clean read-only preflight; it failed with bounded diagnostics and produced no artifact. — Complete
- No local test suite runs. No customer plan approval, apply, or destroy occurs. — Required boundary

## Tests / validation performed

- `docs/test/test650.md` records the v98 and v99 release, preflight, and terminal hosted results.
- GitHub CI run `47268954280` on initial implementation head `52859c7d` found the missing required ticket heading, two stale v98 fixture expectations, a test ID changed by normalization, and a wrong-field regression case that activated credential validation. These findings are corrected in the current candidate.
- Final-head GitHub CI run `47269659924` passed docs-conventions, cloud-contracts, local-e2e, policy, Python, secrets, and supply-chain on `12edffda458aa6e4809fa59ff4617a5bc3439ad2`.
- No local tests were run. All seven required checks passed on final PR head `305d40a095316485045d042a9b8586966f239270` in run `47270403699`; PR #650 is merged.

## Evidence files produced

- `docs/test/test650.md` records the v98 release, preflight, and hosted run.
- Sanitized diagnostics are documented in this ticket and the evidence file; raw model output was not accessed. Ticket651 tracks the v100 follow-up.

## Acceptance status

- v99 implementation and regression coverage are in place; final-head GitHub CI run `47269659924` passed 7/7.
- The v99 hosted acceptance gate was run once after protected deployment and clean preflight, then failed with no artifact. Its terminal run is recorded in `docs/test/test650.md`; the next candidate is tracked in ticket651.
- Customer approval/apply/destroy boundaries remain unchanged.

## Boundaries

This is plan-only acceptance. Do not approve, apply, or destroy the customer workload. Stop at the customer decision boundary if a valid proposal/artifact is produced. Never inspect or persist raw Nova output, credentials, signed URLs, or saved-plan/state bytes.

## Follow-up work

- Merge only after current-head GitHub CI and review findings are clear.
- Release only through the protected exact-SHA control-plane plan/apply workflows after reviewing the sanitized saved-plan summary.
- The single v99 hosted request is complete and terminal; never replay it. Batch the next fixes in the v100 candidate and submit one fresh request only after CI, protected deployment, and clean preflight.
