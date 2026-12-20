# ticket642 — diagnose Nova RDS secret-binding normalization failures

Branch: `fix/nova-secret-binding-diagnostics-642`
PR: #642 (merged as `5b1d796260c01197f79c7a836ba46b839e1177a4`)

## Problem / goal

Use fixed, value-free rejection categories to identify why a hosted Nova
`managed_rds_secret_consumers` binding fails normalization, and make the
expected binding shape explicit in repair guidance. Keep validation strict and
fail-closed.

## Current repo state

- Backend main is `25d1380db2099307e3a0adb526e75aaaf7dd7bcd` (PR #641).
- Hosted v92 run `a1b9b3d4-a8ed-4253-92fb-b14831aad894` failed before proposal
  hash, CodeBuild, artifact, pricing, policy, or Terraform planning. Sanitized
  feedback reported an uncompiled top-level binding, misplaced secret
  references, and missing resource rationales. Raw model output was not read.
- No customer workload was executed.

## Research / references used

- Sanitized hosted run detail for `a1b9b3d4-a8ed-4253-92fb-b14831aad894`.
- `_normalize_nova_managed_rds_secret_consumers` and the strict
  `GeneratedDeploymentProposal` validation path.
- Existing safe feedback sanitizer and repair prioritization tests.

## Work planned for the PR

- Add bounded diagnostics for normalizer rejection points without recording generated IDs, values, or raw model output.
- Include the exact typed binding shape and placement in fixed repair guidance.
- Preserve fail-closed behavior and existing strict schema, graph, and policy checks.
- Add regression tests for successful compilation, all rejection categories, safe sanitization, and combined feedback.
- Update ticket641/test641 with the hosted v92 result.

## Acceptance criteria

- All nine fixed rejection categories are value-free and survive safe failure sanitization. — Met.
- Binding guidance shows the exact four-key shape and requires existing proposal values. — Met.
- Failed normalization remains fail-closed; existing schema, graph, and policy checks are unchanged. — Met.
- Regression tests cover successful compilation, each category, sanitization, and combined feedback. — Met.
- Ticket641/test641 record the hosted v92 result. — Met.
- Focused and full validation pass. — Met; 253 focused tests and `make verify` passed 2,280 tests plus Ruff, Actions configuration, OpenAPI, and Compose checks.
- CI run `47200744214` passed all 7 jobs on implementation head `a7ac66493a5b93ced661cdc595500d0298409601`; the evidence-only update below needs final-head CI. — Met for implementation head; final PR head pending.
- One fresh same-digest hosted plan-only run reaches an inspectable, costed, policy-checked saved plan. — Pending.

## Boundaries

- Never read raw Nova output, saved plan, or Terraform state.
- Do not retry v92 run `a1b9b3d4-a8ed-4253-92fb-b14831aad894`.
- Keep the customer revision unapproved. No customer workload apply or destroy.

## Acceptance status

- All nine failure categories stay within a fixed enum and survive sanitization. — Met.
- The guidance identifies the exact binding object shape. — Met.
- Focused and full validation pass. — Met.
- Final-head PR CI and the next same-digest hosted plan-only run. — Pending.

## Tests / validation performed

- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest -q tests/test_terraform_generation.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py` — 253 passed.
- `make verify VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,280 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose config passed. One existing Starlette/httpx deprecation warning.
- `git diff --check` — passed.
- PR CI `47200744214` — all 7 jobs passed on implementation head `a7ac66493a5b93ced661cdc595500d0298409601`.

## Evidence files produced

- `docs/test/test642.md`
- Updated `docs/tickets/ticket641.md` and `docs/test/test641.md`

## Follow-up work

- The v93 same-digest plan-only run `5aeb529d-5eee-4a3c-8412-5b6bb45971f4` failed before proposal hash, CodeBuild, artifact, Terraform plan, pricing, or policy result. It reported `provider_unavailable`, one attempt, zero input/output tokens, 34,581 ms, cost unavailable. The same-account inference profile is active and IAM simulation allows invocation, but no exact provider error category was retained. No raw output or customer action occurred; do not retry the run.
- PR #643 (`docs/tickets/ticket643.md`) adds fixed provider error categories to run diagnostics so a later hosted attempt can distinguish access, quota, transport, timeout, model, request, and service failures without exposing raw error messages.
- First hosted saved-plan acceptance gate remains open until a valid artifact is inspected.
