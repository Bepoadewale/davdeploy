# ticket646 — identify Nova structured-response failure branches safely

Branch: `fix/nova-v95-response-diagnostics-646`
PR: https://github.com/Bepoadewale/davdeploy/pull/646

## Problem / goal

One v94 hosted plan-only request passed the Bedrock/IAM/configuration preflight but failed before proposal generation with `structured_response_invalid`, zero reported tokens, and no provider error category. The safe diagnostic did not identify which structured-response validation branch failed. Improve the next hosted diagnosis without retaining raw provider content.

## Current repo state

- Main contains PR #645 merge `49c56171de84b983b93cf55bf93bcfba9a4e37f9`; exact control-plane apply `47228888579` succeeded.
- One post-release v94 hosted request `ac109f86-13f9-4f5a-b4df-7fddd0e59aa0` is terminal FAILED and must not be replayed. Its safe evidence is in `docs/test/test646.md` and the private Nova status ledger.
- No proposal digest, artifact, costed plan, policy result, CodeBuild build, or customer workload action exists.
- No local test suites are run; required GitHub CI is the validation gate.

## Research / references used

- `docs/DEVELOPMENT_WORKFLOW.md` and root `AGENTS.md`.
- Hosted v94 run diagnostics and Bedrock read-only metrics captured after PR #645 deployment.
- Structured-response validation branches in `apps/api/src/davdeploy/model_gateway.py`, propagation through `terraform_generation.py`, and persisted safe diagnostics in `service.py`.

## Work planned for the PR

- [x] Add a fixed allowlist of structured-response categories for envelope, usage, token counts, metrics/metadata, content, tool-use shape, stop reason, and JSON decoding failures.
- [x] Attach the category at the exact validation branch and propagate it to hosted run diagnostics without raw provider text, payloads, or arbitrary exception strings. Keep timeout and AWS SDK provider-error categories distinct.
- [x] Advance generation identity to v95, add regression coverage for malformed-response categories and safe persistence, and keep hosted behavior/permissions unchanged.
- Use only required GitHub CI. After merge and protected exact-SHA deployment, run read-only preflight and make exactly one fresh plan-only request.

## Acceptance criteria

- Malformed structured responses expose one fixed branch category; no provider/model response content is persisted. — Implemented; CI passed
- Provider exceptions remain classified only by existing fixed provider categories; timeouts remain distinct. — Implemented; CI passed
- Regression coverage verifies branch categories and persistence safety. — Implemented; CI passed
- Required GitHub CI passes; no local test suite is run. — Pass, run `47234212057` (7/7 jobs)
- One fresh hosted plan-only request occurs only after exact-SHA deployment and clean preflight. — Pending
- No customer plan decision, approval, apply, or destroy occurs. — Met

## Acceptance status

- v94 hosted evidence is recorded. Bounded response-category implementation is committed and all seven final-head CI jobs passed; next gate is merge and protected deployment.

## Tests / validation performed

- No local tests, per owner instruction. GitHub CI run `47233497278` failed in
  both Python and local-e2e jobs: all 11 test failures shared a missing
  forwarding parameter between the malformed-response classifier and the
  bounded failure builder. The allowlisted category is now passed through the
  builder. Corrected candidate passed all seven jobs in GitHub CI run
  `47234212057`.
- v94 run `ac109f86-13f9-4f5a-b4df-7fddd0e59aa0` is historical evidence only and must never be retried.

## Evidence files produced

- `docs/test/test646.md` records the v94 hosted result and read-only diagnosis. Add the v95 hosted outcome only after the new release and single authorized plan-only request.

## Boundaries

- Never replay v94 or any earlier failed run ID.
- Keep the PR limited to safe diagnostics and regression coverage; do not change customer workload scope or model permissions.
- Use at most one fresh plan-only request after merge, exact control-plane deployment, and clean preflight.
- Never read raw Nova output, saved-plan bytes, Terraform state, or signed URLs.
- Stop at the customer decision boundary; do not approve/apply/destroy.

## Follow-up work

- Use the next single hosted result to choose the next candidate. Batch any further actionable findings before another release.
