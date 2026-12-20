# ticket639 — combine resource completeness and identifier repair feedback

Branch: `fix/nova-resource-guidance-639`
PR: #639

## Problem / goal

The first hosted request after PR #638's v89 protected release did not produce a proposal or saved plan. The run exhausted five generation attempts, then reported an uncertain provider outcome. Its sanitized validation feedback combined missing resource rationales with invalid Terraform `name` and `resource_id` patterns. The existing guidance described those fields separately; Nova did not repair them together.

## Current repo state

- Backend `main` is `178506e85eb660ab332040f0f26267968f3b5903` (PR #638 merged and protected release verified).
- Hosted run `3a72584a-f8ea-4f66-a094-14673060b7af` used prompt `terraform-nova2-contract-v89`, made five attempts/four retries, and ended with safe failure code `provider_unavailable` after 116,221 ms. It reported 52,954 input and 12,456 output tokens; estimated cost is unavailable.
- Sanitized validation feedback contains two missing `resources[*].rationale`, one `resources[*].name` pattern mismatch, and one `resources[*].resource_id` pattern mismatch. No proposal hash, CodeBuild build ID, saved artifact, Terraform plan, or customer workload action exists.
- The uncertain attempt was explicitly abandoned with `reconcile-generation`, producing terminal `GENERATION_ATTEMPT_ABANDONED`; it was not retried. The submitted customer revision remains unapproved with `decision=null`.

## Research / references used

- Safe authenticated run diagnostics for `3a72584a-f8ea-4f66-a094-14673060b7af` from `GET /api/v1/generated-plan-runs/{run_id}`.
- `apps/api/src/davdeploy/terraform_generation.py`: `_apply_combined_repair_guidance`, `_RESOURCE_NAME_GUIDANCE`, `_ID_PATTERN_GUIDANCE`, and `_RESOURCE_REQUIRED_FIELD_GUIDANCE`.
- `apps/api/src/davdeploy/service.py`: uncertain generation requires explicit reconciliation before a fresh request.

## Work planned for the PR

- Add fixed combined guidance when missing resource rationales appear with invalid resource names or IDs. Require complete resource objects, unique IDs matching the ID pattern, separate snake_case Terraform names, a rationale for every resource, and unchanged references, graph, requirements, and valid fields.
- Keep the strict typed schema unchanged and add regression coverage proving repeated feedback entries receive the combined guidance without exposing model values.
- Advance the prompt version to v90 and update current version assertions.
- Update ticket638/test638 with the merged release and post-v89 hosted evidence.

## Acceptance criteria

- Combined rationale and identifier feedback is attached to each relevant sanitized issue. — Met locally; regression covers repeated rationales, both invalid identifier fields, and unrelated health feedback.
- Guidance preserves the existing architecture, resource graph, requirements, and strict validator. — Met; no contract or validator constraints changed.
- Focused tests, Ruff, full verification, and PR-numbered docs conventions pass. — Focused 155 tests and full `make verify` passed (2,267 tests, Ruff, Actions configuration, OpenAPI, and Compose); `GITHUB_PR_NUMBER=639 ... scripts/check_doc_conventions.py` passed.
- Final-head CI passes before merge. — Pending
- A single fresh post-v90 same-digest request reaches an inspectable, valid, costed, policy-checked saved plan. — Pending; this PR alone cannot establish it.

## Acceptance status

- Combined rationale and identifier feedback is attached to each relevant sanitized issue. — Met; local regression verifies every affected issue receives the fixed combined guidance.
- Guidance preserves the existing architecture, resource graph, requirements, and strict validator. — Met; the typed schema is unchanged.
- Focused tests, Ruff, full verification, and PR-numbered docs conventions pass. — Focused 155 tests and full `make verify` passed (2,267 tests, Ruff, Actions configuration, OpenAPI, and Compose); PR-numbered docs convention check passed.
- Final-head CI passes before merge. — Pending.
- A single fresh post-v90 same-digest request reaches an inspectable, valid, costed, policy-checked saved plan. — Pending.

## Tests / validation performed

`PYTHONPATH=apps/api/src .../.venv-pr399/bin/python -m pytest -q tests/test_terraform_generation.py` — 155 passed. `make verify VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,267 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose config passed. `GITHUB_PR_NUMBER=639 .../.venv-pr399/bin/python scripts/check_doc_conventions.py` passed. One existing Starlette/httpx deprecation warning.

## Evidence files produced

- `docs/test/test639.md`.
- Updated `docs/tickets/ticket638.md` and `docs/test/test638.md`.

## Boundaries

- Do not retry v89 run `3a72584a-f8ea-4f66-a094-14673060b7af`.
- Do not relax resource validation or alter the customer requirements.
- Keep the submitted customer revision decision null. No customer approval, apply, or destroy.
- Protected control-plane plan/apply is limited to the exact reviewed `main` release plan.

## Follow-up work

After merge, run merged-main CI and protected plan/apply for the exact main SHA. Verify the release package, migrations, and `/healthz`; then create one fresh same-digest unapproved review revision and submit one v90 plan-only request. Inspect only the safe artifact detail. Stop at the customer plan decision boundary.

## Post-release result

PR #639 merged as `91c0f26f8faacb34c8b913c27cc65114f1455208`. Its post-release run `5268ba5e-cdbb-42bf-a39c-4ee283cc397e` failed `NOVA_GENERATION_FAILED` before a proposal or artifact, after five attempts/four retries. Safe diagnostics reported missing resource rationales and an uncompiled RDS secret binding. The uncertain v89 attempt was not retried; this v90 attempt was terminal, with no customer execution.

The diagnostic omitted combined feedback guidance because `NovaTerraformGenerationFailed` filters fixed guidance through `_ALLOWED_FEEDBACK_GUIDANCE`, which did not contain the combined secret-binding/rationale or the new v90 resource-completeness/identifier guidance. PR #640 adds both allowlist entries and tests that the sanitized failure retains them, then advances the prompt to v91.
