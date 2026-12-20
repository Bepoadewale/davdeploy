# ticket640 — preserve combined Nova repair guidance in safe diagnostics

Branch: `fix/nova-feedback-guidance-allowlist-640`
PR: #640

## Problem / goal

The hosted v90 request failed before producing a proposal or plan. Its safe diagnostics showed both missing resource rationales and an uncompiled managed RDS secret binding, but the binding feedback did not contain the combined repair guidance that source code had generated. Investigation found the failure-object sanitizer only persists fixed guidance listed in `_ALLOWED_FEEDBACK_GUIDANCE`; the combined binding/rationale guidance and the new combined resource-completeness/identifier guidance were both missing from that allowlist.

## Current repo state

- Backend `main` is `91c0f26f8faacb34c8b913c27cc65114f1455208` (PR #639 merged and v90 control-plane release verified).
- Hosted run `5268ba5e-cdbb-42bf-a39c-4ee283cc397e` used prompt v90 and failed `NOVA_GENERATION_FAILED` before proposal hash, CodeBuild, artifact, or Terraform plan. Safe diagnostics reported five attempts/four retries, 65,722 input tokens, 13,349 output tokens, 72,350 ms, and unknown cost.
- Sanitized validation feedback included `resources[*].rationale` missing and `managed_rds_secret_consumers` uncompiled. The binding issue had no persisted guidance even though `_apply_combined_repair_guidance` assigned a fixed combined string.
- The customer revision remains submitted with `decision=null`. No customer workload was approved, applied, or destroyed.

## Research / references used

- Safe authenticated diagnostics for hosted run `5268ba5e-cdbb-42bf-a39c-4ee283cc397e` from `GET /api/v1/generated-plan-runs/{run_id}`.
- `apps/api/src/davdeploy/terraform_generation.py`: `_apply_combined_repair_guidance`, `_ALLOWED_FEEDBACK_GUIDANCE`, and `NovaTerraformGenerationFailed.__init__`.
- `tests/test_terraform_generation.py`: direct feedback tests did not assert that both combined guidance strings survive exception sanitization.

## Work planned for the PR

- Add `_COMBINED_SECRET_BINDING_AND_RATIONALE_GUIDANCE` and `_COMBINED_RESOURCE_COMPLETENESS_AND_IDENTIFIERS_GUIDANCE` to the allowlist of fixed safe feedback.
- Add regression assertions that each combined string survives `NovaTerraformGenerationFailed` sanitization and remains attached to all affected feedback items.
- Advance the prompt label from v90 to v91 and update current prompt-version assertions.
- Update ticket639/test639 with the observed post-v90 result and the sanitizer allowlist cause.

## Acceptance criteria

- Both combined guidance values survive safe failure sanitization. — Met locally; regression asserts each persists through `NovaTerraformGenerationFailed`.
- Validation feedback retains combined instructions without exposing model values. — Met; tests verify only fixed guidance and canonical fields survive.
- Focused tests, Ruff, full verification, and PR-numbered docs conventions pass. — Focused 155 tests and `make verify` passed (2,267 tests, Ruff, Actions configuration, OpenAPI, Compose); `GITHUB_PR_NUMBER=640 ... scripts/check_doc_conventions.py` passed.
- Final-head CI passes before merge. — Pending
- A single fresh post-v91 same-digest request reaches an inspectable, valid, costed, policy-checked saved plan. — Pending; this PR alone cannot establish it.

## Acceptance status

- Both combined guidance values survive safe failure sanitization. — Met; dedicated regression checks cover both strings.
- Validation feedback retains combined instructions without exposing model values. — Met; no raw model output is used or persisted.
- Focused tests, Ruff, full verification, and PR-numbered docs conventions pass. — Focused 155 tests and `make verify` passed (2,267 tests, Ruff, Actions configuration, OpenAPI, Compose); PR-numbered docs convention check passed.
- Final-head CI passes before merge. — Pending.
- A single fresh post-v91 same-digest request reaches an inspectable, valid, costed, policy-checked saved plan. — Pending.

## Tests / validation performed

`PYTHONPATH=apps/api/src .../.venv-pr399/bin/python -m pytest -q tests/test_terraform_generation.py` — 155 passed. `make verify VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,267 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose config passed. `GITHUB_PR_NUMBER=640 .../.venv-pr399/bin/python scripts/check_doc_conventions.py` passed. One existing Starlette/httpx deprecation warning.

## Evidence files produced

- `docs/test/test640.md`.
- Updated `docs/tickets/ticket639.md` and `docs/test/test639.md`.

## Boundaries

- Do not retry v90 run `5268ba5e-cdbb-42bf-a39c-4ee283cc397e`.
- Do not relax the typed deployment contract or alter customer requirements.
- Keep the submitted customer revision decision null. No customer approval, apply, or destroy.
- Limit protected control-plane apply to the exact reviewed saved plan for the merged release commit.

## Follow-up work

After merge, run merged-main CI and the protected plan/apply for the exact main SHA. Verify release package identity, migrations, and `/healthz`, then submit one fresh same-digest plan-only request under v91. Inspect only safe artifact detail and stop at the customer decision boundary.

## Post-v91 hosted result

- PR #640 merged as `91de477800e51c52a94c9da0097c8b6bfb883cb5`; final-head and merged-main CI passed. The exact protected saved plan and apply succeeded, migrations and all six control-plane Lambda package hashes were verified, and `/healthz` returned HTTP 200.
- The single fresh same-digest v91 plan-only request was run as `7f535ae0-a83f-4e09-a1f0-e097c23849e4`. It failed terminally before proposal hash, CodeBuild, artifact, Terraform plan, price, or policy. Safe diagnostics identified `aws_iam_role` → `aws_lambda_function`, reference type `aws_arn`, and `reference_field_category=other`; the target had no declared output. It exhausted five attempts/four retries. No customer workload action occurred.
- PR #641 addresses this exact next blocker with fixed schema-backed feedback and negative pair/type tests. Do not retry run `7f535ae0-a83f-4e09-a1f0-e097c23849e4`.
