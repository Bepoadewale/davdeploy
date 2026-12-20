# ticket649 — Nova opaque resource ID recovery

Branch: `fix/nova-v98-id-recovery-649`
PR: https://github.com/Bepoadewale/davdeploy/pull/649

## Problem / goal

Hosted v97 run `950f11f4-1c14-475d-a2b9-b3f53d05af66` passed post-release preflight but again failed proposal validation with a `string_pattern_mismatch` at `resources[*].resource_id`. The bounded error does not contain the original model value, and raw output remains off limits. PR #648 handled ordinary malformed labels but intentionally left sensitive-looking, account-number, duplicate, and over-limit IDs untouched. Extend canonicalization for bounded opaque IDs without echoing them, and give the model a value-free repair instruction when duplicate IDs make references ambiguous.

## Current repo state

- Main is `5f3a046f1a3c512d47dda438ab6c4d2533b40467` (PR #648).
- v97 is deployed. Its one hosted plan-only request failed after five bounded attempts; no proposal artifact or Terraform plan was produced, and no customer mutation occurred.
- PR #648's v97 failure is recorded in `docs/test/test648.md` and `docs/tickets/ticket648.md`.
- Owner instruction: do not run local test suites for the active Nova hosted goal; use GitHub CI and the authorized hosted gate.

## Research / references used

- Bounded API diagnostics for hosted run `950f11f4-1c14-475d-a2b9-b3f53d05af66`; no raw model output accessed.
- `apps/api/src/davdeploy/nova_contract_generation.py`: current ID canonicalizer and exact graph-reference rewriting.
- `apps/api/src/davdeploy/terraform_generation.py`: bounded validation feedback and prompt identity.
- `tests/test_nova_resource_id_normalization.py` and `tests/test_terraform_generation.py`.
- `docs/DEVELOPMENT_WORKFLOW.md`.

## Work planned for the PR

- [x] Map bounded sensitive-looking, account-number, and unsupported-spelling IDs to generic safe IDs without copying their source values into output; keep unique valid IDs unchanged and rewrite exact references.
- [x] Detect duplicate source IDs without exposing values; keep ambiguous graphs unchanged and give a fixed repair instruction to the model.
- [x] Keep over-limit and malformed-shape inputs fail-closed.
- [x] Advance the contract identity to v98 and update regression expectations.
- [x] Record the v97 terminal result in test648 and ticket648.
- [x] Add PR #649 ticket and v97 baseline evidence.
- [x] Run required GitHub CI only and resolve findings on this PR. CI run `47260936440` passed all seven jobs on commit `4ccd111f24b176df8123ea6b25d99df868107252` after fixing import ordering found in run `47260305672`.
- [ ] After merge and protected exact-SHA deployment, perform read-only preflight and at most one fresh v98 plan-only hosted request; append its result to `docs/test/test649.md`.

## Acceptance criteria

- Bounded nonduplicate malformed IDs normalize to unique schema-valid values and all exact references remain bound to the same resources. — Implemented; CI passed
- Duplicate IDs remain unmodified and receive value-free model repair guidance. — Implemented; CI passed
- Over-limit and malformed-shape IDs remain fail-closed. — Implemented; CI passed
- GitHub CI passes; no local test suite is run. — Pass, run `47260936440`, seven jobs
- One fresh v98 hosted request follows merged code, protected exact-SHA deployment, and clean read-only preflight. — Pending
- No customer approval, apply, or destroy occurs. — Required boundary

## Acceptance status

- Code and regression coverage are implemented; run `47260936440` passed all seven jobs on `4ccd111f24b176df8123ea6b25d99df868107252`.
- v98 hosted acceptance is pending CI, release, and preflight.
- Customer decision boundary is preserved.

## Tests / validation performed

- No local tests were run, per owner instruction.
- PR CI run `47260305672` found Ruff import ordering; the hosted integration job stopped at that lint failure. Corrected in commit `4ccd111f`.
- PR CI run `47260936440`: docs-conventions, cloud-contracts, local-e2e, policy, Python, secrets, and supply-chain passed on PR head `4ccd111f24b176df8123ea6b25d99df868107252`.
- Baseline v97 hosted result: run `950f11f4-1c14-475d-a2b9-b3f53d05af66`, failed `proposal_invalid`; safe feedback reports `resources[*].resource_id` pattern mismatch. No artifact or plan was produced.
- Initial PR CI run `47260305672` failed Ruff import ordering in the new test imports; GitHub `local-e2e` stopped at lint for the same issue. Docs, policy, secrets, supply-chain, and cloud-contract checks passed. Corrected on this PR; no local tests were run.
- Required GitHub CI will validate the PR head.

## Evidence files produced

- `docs/test/test648.md` records the v97 result on PR #648.
- `docs/test/test649.md` records the v97 baseline and will record the v98 hosted result.

## Boundaries

Keep hosted requests plan-only. Do not approve, apply, or destroy the customer workload. Stop at the customer decision boundary if a valid plan is produced. Never inspect or persist raw Nova output, credentials, signed URLs, or saved-plan/state bytes.

## Follow-up work

- Merge only after final-head CI and review state are clear.
- Deploy only through the protected exact-SHA control-plane plan/apply workflow.
- Submit no more than one fresh v98 hosted request after clean preflight.
