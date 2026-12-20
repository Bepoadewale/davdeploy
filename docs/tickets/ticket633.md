# ticket633 — make the v87 hosted proposal repair actionable

Branch: `fix/nova-v87-guidance-633`
PR: #633 — improve Nova v87 combined proposal guidance

## Problem / goal

Improve the pinned Nova proposal and bounded-repair guidance after the hosted
v86 request exhausted its retries without producing a saved-plan artifact.
Keep the fix within the typed proposal contract, preserve the synthetic
application requirements, and leave all policy, approval, and execution
controls deterministic.

## Current repo state

- Backend `main` is merged PR #632 at `dd2fdbe80f6bbf58b51b0685a59b4a853d79434b`.
- Hosted run `c613b7e5-8e1a-40e3-9bee-6c1602acbd8b` used prompt
  `terraform-nova2-contract-v86`; it exhausted five attempts/four retries and
  ended `RECONCILIATION_REQUIRED` with `provider_unavailable`.
- The uncertain generation attempt was explicitly reconciled to
  `GENERATION_ATTEMPT_ABANDONED`. It produced no proposal digest, artifact, or
  build and cannot apply or destroy resources.
- Safe validation feedback again identified misplaced secret references for
  Lambda and IAM policy resources, missing per-resource rationales, and an
  unclassified extra `proposal` field.
- The first hosted acceptance gate is still an inspectable, costed,
  policy-checked saved plan. The synthetic customer workload remains
  unapproved and unapplied.

## Research / references used

- `docs/test/test632.md`: exact safe hosted v86 diagnostics and reconciliation.
- `apps/api/src/davdeploy/terraform_generation.py`: prompt contract, safe
  feedback allowlists, and combined repair selection.
- `apps/api/src/davdeploy/generated_deployment_contract.py`: strict typed
  proposal and RDS-managed secret reference rules.
- `tests/test_terraform_generation.py`: existing feedback and fail-closed
  regression coverage.

## Work planned for the PR

- Review the merged v86 prompt and feedback mappings against safe v86
  diagnostics.
- Make one narrow prompt/repair change with a complete schema-compatible
  example that demonstrates the supported RDS-managed secret binding,
  resource rationales, and single proposal envelope together.
- Keep validation and secret policy fail-closed; do not infer or move model
  values through arbitrary resource arguments.
- Bump the prompt identity to v87 and add regression tests for the combined
  repair contract and preserved customer requirements.
- Record the v86 outcome in `docs/test/test632.md`; reserve
  `docs/test/test633.md` for the next single hosted plan-only attempt.

## Acceptance criteria

- [x] Exact safe v86 diagnostics and reconciliation outcome are recorded in
  `docs/test/test632.md`.
- [x] v87 guidance gives a coherent complete example for the combined failure
  without weakening schema, secret, policy, or trusted-context validation.
- [x] Regression tests verify deterministic combined-feedback selection and
  existing fail-closed behavior remains covered.
- [x] Focused local validation passed; final-head required CI checks remain
  pending.
- [ ] After merge and exact-SHA control-plane deployment, one fresh plan-only
  request is evaluated; no customer workload approval, apply, or destroy.
- [ ] Hosted evidence states whether an inspectable, priced, policy-checked
  saved plan was produced.

## Acceptance status

The combined-feedback repair and regression test are implemented. The v86
result is recorded. Local focused validation is green; final PR CI and the new
hosted v87 result remain pending.

## Tests / validation performed

- `pytest -q tests/test_terraform_generation.py tests/test_customer_plan_review.py tests/test_nova_plan_runs.py` — 235 passed; one existing Starlette/httpx deprecation warning.
- Ruff on the changed Python files — passed.
- `python scripts/check_doc_conventions.py` — passed.
- `git diff --check` — passed.

## Evidence files produced

- `docs/test/test632.md`: hosted v86 provider uncertainty, safe schema
  feedback, and explicit reconciliation.
- `docs/test/test633.md`: reserved for the single hosted v87 request.

## Boundaries

- No customer workload approval, apply, destroy, or resource cleanup is part of
  this ticket.
- Do not replay v86 or repeat an accepted plan-run request.
- Keep the same immutable synthetic content digest for a fresh review-only
  revision if the hosted API requires it.

## Follow-up work

- If v87 fails, use its bounded safe diagnostics to choose the next smallest
  implementation slice; do not claim the first hosted gate is met.
