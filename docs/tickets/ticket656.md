# ticket656 — normalize Lambda execution-role ARN references

PR: https://github.com/Bepoadewale/davdeploy/pull/656
Branch: `fix/nova-v104-iam-role-arn-656`

## Problem / goal

The single hosted v103 request failed with a typed reference to an unknown output on an `aws_iam_role` used by `aws_lambda_function.role`. Existing guidance described the provider-computed role ARN, but Nova still returned an invalid output name. Add a narrow deterministic normalizer before strict contract validation and retain one fresh hosted plan-only request as the acceptance check.

## Current repo state

- Main includes v103 merge SHA `0d146afe4927b0bed3dd8dd3fefe9e2cbb75d5b8`; its release and single hosted failure are recorded in `docs/test/test654.md`.
- The v103 run `14fefece-d2e4-43d3-87c0-8e26b8be49a7` is terminal and must not be replayed.
- PR #656 is a draft; no v104 request has been sent.

## Research / references used

- `docs/test/test654.md` records the sanitized `unknown_reference_output` diagnostic and release evidence.
- Existing `normalize_lambda_apigatewayv2_invoke_arn_reference` is the pattern for precise typed-edge normalization.
- The provider schema remains authoritative for the computed `aws_iam_role.arn` output; strict proposal and plan validation remain in place.

## Work planned for the PR

- [x] Repair only a complete `resource_reference` with `value_type=aws_arn` from an existing Lambda `role` argument to an exact `aws_iam_role` target.
- [x] Add the provider-computed `arn` output only when absent and rewrite only that reference to `arn`.
- [x] Fail closed for malformed or ambiguous IDs, wrong consumer/target/field/type, or invalid, sensitive, or duplicate ARN output declarations.
- [x] Advance the prompt contract to v104 and add regression cases including source immutability.
- [ ] Pass required final-head and merged-main CI.
- [ ] Complete exact-SHA protected release, fresh read-only preflight, and one v104 hosted plan-only request.

## Acceptance criteria

- The exact previously failing typed edge is corrected deterministically before strict validation.
- Wrong or ambiguous graph shapes stay unchanged and are handled by the existing strict validator.
- CI passes on the reviewed PR head and merged `main`.
- One fresh v104 hosted plan-only request follows deployment and read-only preflight; no customer decision, apply, or destroy occurs.

## Acceptance status

- The narrow normalizer, prompt bump, and regression coverage are implemented.
- Initial CI run `47326882551` identified outdated prompt-version fixtures, an outdated expected retry, and missing documentation headings. These are being corrected together; final CI remains pending.
- The v103 failure is recorded, terminal, and will not be replayed.

## Tests / validation performed

- `git diff --check` — passed (whitespace only).
- Local test suites are not run under the active Nova owner preference.
- The first GitHub CI run reported three test failures (the two stale v103 expectations and the IAM retry expectation) and a documentation-convention failure. The fixed head must pass all required GitHub Actions checks.

## Evidence files produced

- `docs/test/test654.md` — v103 release and terminal hosted failure evidence.
- `docs/test/test656.md` — v104 acceptance record; hosted request is pending.

## Boundaries

Never replay the terminal v103 run. Do not approve, apply, or destroy customer workload infrastructure. Never inspect or persist raw model output, customer payloads, credentials, signed URLs, saved plans, or Terraform state. Stop at a valid review-only plan.

## Follow-up work

After final-head CI passes, deploy the exact merged SHA, complete the read-only provider/API preflight, and send at most one v104 request. Batch any new bounded failure findings before the next candidate.
