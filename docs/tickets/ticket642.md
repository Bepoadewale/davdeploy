# ticket642 — diagnose Nova RDS secret-binding normalization failures

Branch: `fix/nova-secret-binding-diagnostics-642`
PR: draft bootstrap pending

## Goal

Use fixed, value-free rejection categories to identify why a hosted Nova
`managed_rds_secret_consumers` binding fails normalization, and make the
expected binding shape explicit in repair guidance. Keep validation strict and
fail-closed.

## Current state

- Backend main is `25d1380db2099307e3a0adb526e75aaaf7dd7bcd` (PR #641).
- Hosted v92 run `a1b9b3d4-a8ed-4253-92fb-b14831aad894` failed before proposal
  hash, CodeBuild, artifact, pricing, policy, or Terraform planning. Sanitized
  feedback reported an uncompiled top-level binding, misplaced secret
  references, and missing resource rationales. Raw model output was not read.
- No customer workload was executed.

## Work and acceptance criteria

- Add bounded diagnostics for normalizer rejection points without recording
  generated IDs, values, or raw model output. — Pending
- Include the exact typed binding shape and placement in fixed repair guidance. — Pending
- Preserve fail-closed behavior and existing strict schema, graph, and policy checks. — Pending
- Add regression tests for successful compilation, rejection categories,
  sanitization, and combined feedback. — Pending
- Update ticket641/test641 with the hosted v92 result. — Pending
- Focused and full validation pass. — Pending
- Required PR CI passes on the final head before merge. — Pending
- One fresh same-digest hosted plan-only run reaches an inspectable, costed,
  policy-checked saved plan. — Pending

## Boundaries

- Never read raw Nova output, saved plan, or Terraform state.
- Do not retry v92 run `a1b9b3d4-a8ed-4253-92fb-b14831aad894`.
- Keep the customer revision unapproved. No customer workload apply or destroy.

## Evidence and follow-up

- Test evidence: `docs/test/test642.md` (to be added).
- First hosted saved-plan acceptance gate remains unmet until a valid artifact is
  produced and inspected.
