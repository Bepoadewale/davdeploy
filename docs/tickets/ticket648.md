# ticket648 — Nova resource identifier canonicalization

Branch: `fix/nova-v97-resource-id-648`
PR: https://github.com/Bepoadewale/davdeploy/pull/648

## Problem / goal

Hosted v96 run `3d66031a-5959-41c1-aa17-c4a0c2db1de6` passed read-only preflight but failed proposal validation after five bounded attempts. Safe feedback identified a `string_pattern_mismatch` at `resources[*].resource_id`. The existing canonicalizer repairs ordinary malformed labels but deliberately leaves unsafe or unsupported source strings unchanged. The bounded feedback does not reveal the original ID, so its exact shape remains unknown. Extend canonicalization for bounded, non-sensitive opaque strings and rewrite exact graph references while retaining strict rejection for ambiguous or sensitive-looking inputs.

## Current repo state

- Main is `249e6972c725388d64db6daf40e8ccb281e53996` (PR #647).
- v96 is deployed; one fresh hosted request failed on resource identifier pattern validation. No artifact or plan was produced and no customer mutation occurred.
- `docs/DEVELOPMENT_WORKFLOW.md` defines the batch-fix, read-only preflight, and one-watcher process.
- Owner instruction: do not run local test suites for the active Nova hosted goal; use GitHub CI and the authorized hosted gate.

## Research / references used

- Bounded, allowlisted diagnostics for hosted run `3d66031a-5959-41c1-aa17-c4a0c2db1de6`; no raw model output accessed.
- `apps/api/src/davdeploy/nova_contract_generation.py`: current identifier normalization and graph-reference rewriting.
- `tests/test_nova_resource_id_normalization.py`: normalization and fail-closed regression coverage.
- `docs/DEVELOPMENT_WORKFLOW.md`.

## Work planned for the PR

- [x] Extend safe canonicalization to opaque punctuation/non-ASCII source labels without copying model text into canonical IDs or diagnostics.
- [x] Rewrite exact declared references in dependencies, typed arguments, health assertions, and cost assumptions.
- [x] Preserve fail-closed behavior for duplicate, sensitive-looking, account-number, and over-limit identifiers.
- [x] Advance prompt/contract identity to v97 and update version expectations.
- [x] Use required GitHub CI only; fix findings on this PR. CI runs `47253790824` and `47254439525` passed all seven jobs on commits `0916f4d0c6641b5adc0bd4b20b9a0921c6a442a3` and `d1c5797052c7a00e846dccec759d4e2bc3c07993`.
- [x] After merge and exact-SHA control-plane deployment, perform read-only preflight and at most one fresh v97 plan-only hosted request. — Run `950f11f4-1c14-475d-a2b9-b3f53d05af66` failed with `resources[*].resource_id` pattern feedback.
- [x] Record the terminal hosted result and customer decision boundary in `docs/test/test648.md`.

## Acceptance criteria

- Safe malformed identifiers become unique schema-valid IDs and all exact references remain bound to the same resources. — Implemented; CI passed
- Duplicate, sensitive-looking, account-number, and oversized IDs remain rejected. — Implemented; CI passed
- GitHub CI passes; no local test suite is run. — Pass, runs `47253790824` and `47254439525`, seven jobs each
- Hosted v97 request followed merged code, protected exact-SHA deployment, and clean read-only preflight; proposal validation failed. — Request performed; acceptance remains unmet
- No customer approval, apply, or destroy occurs. — Required boundary

## Acceptance status

- Normalization and regression cases are implemented; CI runs `47253790824` and `47254439525` each passed 7/7. Latest completed run was on `d1c5797052c7a00e846dccec759d4e2bc3c07993`.
- Hosted v97 gate was attempted once after CI, exact-SHA release, and clean preflight; it failed proposal validation. PR #649 addresses the residual identifier failure.
- Customer decision boundary is preserved.

## Tests / validation performed

- No local tests were run, per owner instruction.
- Hosted v96 baseline: run `3d66031a-5959-41c1-aa17-c4a0c2db1de6`, terminal `FAILED` / `proposal_invalid`; bounded feedback identifies `resources[*].resource_id` pattern mismatch. The single watcher polled at 60-second intervals.
- GitHub CI run `47253790824`: all seven required jobs passed (docs-conventions, cloud-contracts, local-e2e, policy, Python, secrets, supply-chain) on PR head `0916f4d0c6641b5adc0bd4b20b9a0921c6a442a3`.
- GitHub CI run `47254439525`: all seven required jobs passed on PR head `d1c5797052c7a00e846dccec759d4e2bc3c07993`.

## Evidence files produced

- `docs/test/test648.md` records both the v96 baseline and terminal v97 result.

## Boundaries

Keep all hosted requests plan-only. Do not approve, apply, or destroy customer resources. Stop at the customer decision boundary if a valid plan is produced. Never inspect or persist raw Nova output, credentials, signed URLs, or saved-plan/state bytes.

## Follow-up work

- Merge only after final-head GitHub CI, review, and evidence pass.
- Deploy only through the protected exact-SHA control-plane plan/apply workflow.
- No further v97 requests. The next candidate and fresh hosted request are tracked under PR #649.
