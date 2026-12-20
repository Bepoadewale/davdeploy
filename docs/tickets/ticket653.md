# ticket653 — deterministically repair Lambda API integration references

PR: https://github.com/Bepoadewale/davdeploy/pull/653
Branch: `fix/nova-v102-lambda-invoke-arn-653`

## Problem / goal

Make the exact typed reference from an API Gateway v2 Lambda integration to a
Lambda function valid before Nova's bounded retry loop is spent, while retaining
the initialized provider-schema, typed-reference, and policy validation gates.

## Current repo state

- Backend `main` is `e6c940a85e734b712f07ad4bf53f2b4b97b6f7ac`, containing the
  v101 category-specific secret-binding diagnostics.
- Protected v101 plan `47303597929` and apply `47304871146` succeeded. The
  release ZIP matched all six Lambda CodeSha values and `/healthz` was healthy.
- Clean read-only preflight confirmed the US Nova 2 Lite profile is ACTIVE,
  exact-profile IAM simulation allows both invocation actions, quota is
  2,000 requests/minute and 8,000,000 tokens/minute, API Lambda errors and
  throttles were zero, the customer connection is verified with no credentials
  stored or deployment permission, and all 99 prior hosted runs were terminal.
- Exactly one v101 hosted request was made. It failed with
  `unknown_reference_output` for `aws_apigatewayv2_integration.integration_uri`
  referencing an `aws_lambda_function` output as `aws_arn`, after 5 attempts
  and 4 retries. The same bounded diagnostic maps to exact `invoke_arn`
  guidance already present in v101, so another prompt-only reminder is not
  sufficient.
- The v101 run produced no artifact or proposal hash and made no customer
  workload changes. Evidence is in `docs/test/test653.md`.

## Research / references used

- `apps/api/src/davdeploy/nova_contract_generation.py` contains the existing
  graph normalizers for exact API Gateway reference shapes.
- `apps/api/src/davdeploy/terraform_generation.py` runs those normalizers
  before strict proposal model validation and uses prompt version
  `terraform-nova2-contract-v101`.
- The v101 contract already includes bounded Lambda `invoke_arn` repair
  guidance and regression coverage, but the hosted model exhausted all five
  attempts on this exact case.
- The provider schema remains authoritative for computed outputs. The
  normalizer may make only the exact graph repair; it must not authorize or
  synthesize resources, alter customer requirements, or bypass validation.

## Work planned for the PR

- Added a deterministic normalizer for a typed `aws_arn` reference in
  `aws_apigatewayv2_integration.arguments.integration_uri` to its declared
  `aws_lambda_function` target: declare the provider-computed `invoke_arn`
  output when absent and point the existing reference to it.
- The normalizer leaves malformed, ambiguous, duplicate-ID, wrong-type, wrong-field, or
  non-`aws_arn` graphs unchanged so strict validation rejects them.
- The initialized provider schema and existing downstream policy checks remain
  authoritative; the prompt contract version advanced to v102.
- Added regression coverage for the exact repair and fail-closed near misses.
- Recorded the hosted diagnostic and resulting repair behavior in
  `docs/test/test653.md`. No local tests were run.
- Initial required check run `47310510100` exposed two stale v101 prompt-version
  expectations in tests; both are updated to v102. The other five required
  checks passed. Corrected final-head CI remains pending.

## Acceptance criteria

- Exact Lambda `invoke_arn` edge is normalized before proposal validation, so
  this shape no longer spends another model retry.
- Unrelated or malformed references remain unchanged and fail closed.
- Initialized provider-schema validation and policy gates remain downstream
  and authoritative.
- Regression coverage documents the exact repair and fail-closed near misses.
- Required PR checks pass on the final head and merged `main`.
- After protected exact-SHA plan/apply and clean read-only preflight, exactly
  one v102 hosted plan-only request reaches a valid review-only artifact, or its
  terminal failure is recorded for the next batched candidate.
- No customer decision, approval, apply, destroy, or workload mutation occurs.

## Acceptance status

- [x] Exact typed normalizer and regression coverage are implemented.
- [x] Final-head PR checks and merged-main CI pass (runs `47311345023` and
      `47312097119`, 7/7 each).
- [x] Protected v102 release and one clean-preflight hosted request completed;
      its terminal failure is recorded for the next candidate.
- [x] Customer approval, apply, destroy, and workload mutation remain outside
  the scope of this candidate.

## Tests / validation performed

- No local test suite is run under the active Nova owner preference.
- GitHub Actions required checks and one hosted plan-only acceptance request
  are the validation gates.
- `git diff --check` may be used for whitespace only; it is not a test.

## Evidence files produced

- `docs/test/test653.md`

## Validation performed so far

- Implemented `normalize_lambda_apigatewayv2_invoke_arn_reference` and called it
  before strict proposal validation; advanced the prompt version to v102.
- Updated generation regression expectations and added fail-closed coverage for
  the wrong reference value type.
- Added `docs/test/test653.md` with the v101 failure, exact release and
  preflight evidence, and v102 implementation notes.
- `git diff --check` passed. No local tests were run.
- Final-head and merged-main CI passed 7/7. Protected exact-main plan
  `47312906428` succeeded with 0 additions, 8 updates, 0 destroys, and one
  existing Nova plan-role inline-policy drift. Its v2 KMS-encrypted manifest
  matches the exact merge SHA/run/attempt/root; raw plan/state bytes were not
  read.
- Exact saved-plan apply `47313980423` succeeded after approving its exact
  `terraform-apply` environment gate. Apply verification, fresh read-only
  preflight, and the single v102 hosted request completed. The hosted request
  failed with bounded RDS password and missing rationale findings; detailed
  evidence is in `docs/test/test653.md`.

## Boundaries

- Do not replay the terminal v101 run.
- Do not inspect raw model responses, customer payloads, credentials, signed
  URLs, saved-plan bytes, or Terraform state.
- Stop at the customer decision boundary if a valid review-only artifact is
  produced.

## Follow-up work

- Batch any further safe findings discovered in CI or the single hosted run
  before the next candidate release.
- Keep the acceptance record and shared workflow guidance traceable so this
  failure mode is easy for later agents and engineers to recognize.
