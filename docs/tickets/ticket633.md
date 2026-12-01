# Ticket 633: make the v87 hosted proposal repair actionable

## Goal

Improve the pinned Nova proposal and bounded-repair guidance after the hosted
v86 request exhausted its retries without producing a saved-plan artifact.
Keep the fix within the typed proposal contract, preserve the synthetic
application requirements, and leave all policy, approval, and execution
controls deterministic.

## Current state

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

## Research and proposed work

- Review the merged v86 initial prompt and all bounded-repair feedback mappings
  against the exact safe v86 diagnostics.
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

- [ ] Exact safe v86 diagnostics and reconciliation outcome are recorded.
- [ ] v87 guidance gives a coherent complete example for the combined failure
  without weakening schema, secret, policy, or trusted-context validation.
- [ ] Regression tests verify the combined contract and fail-closed cases.
- [ ] Focused validation and all required CI checks pass on the final PR head.
- [ ] After merge and exact-SHA control-plane deployment, one fresh plan-only
  request is evaluated; no customer workload approval, apply, or destroy.
- [ ] Hosted evidence states whether an inspectable, priced, policy-checked
  saved plan was produced.

## Boundaries and follow-up

- No customer workload approval, apply, destroy, or resource cleanup is part of
  this ticket.
- Do not replay v86 or repeat an accepted plan-run request.
- Keep the same immutable synthetic content digest for a fresh review-only
  revision if the hosted API requires it.
- If v87 fails, use its bounded safe diagnostics to choose the next smallest
  implementation slice; do not claim the first hosted gate is met.

## Validation and evidence

- Validation: pending implementation.
- Evidence: `docs/test/test632.md`, `docs/test/test633.md`.
