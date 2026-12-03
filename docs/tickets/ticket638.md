# ticket638 — guide typed health assertion extra fields

Branch: `fix/nova-health-assertion-field-guidance-638`
PR: #638

## Problem / goal

The first plan-only request after the v88 protected release failed before proposal validation completed. Safe diagnostics show Nova repeatedly emitted `health_assertions[*].operation` on two assertions. The strict contract supports that field only on `database_roundtrip`; no targeted guidance was returned for extra fields elsewhere under `health_assertions`.

## Current repo state

- PR #638 merged as `178506e85eb660ab332040f0f26267968f3b5903`; its protected control-plane release and merged-main CI are verified below.
- At PR #638's start, backend `main` was `27d7806d73710192c669b982baef0a6f6f1c2097` (PR #637 merged and protected release verified).
- Hosted run `4560c750-46d4-4546-9616-3f784cd1cbf7` failed `NOVA_GENERATION_FAILED` before a proposal hash, CodeBuild, artifact, or Terraform plan. It used `terraform-nova2-contract-v88`, with five attempts, four retries, 67,300 input tokens, 11,850 output tokens, 70,849 ms, and unknown cost.
- Sanitized feedback contains two `extra_forbidden` errors at `health_assertions[*].operation`, with no guidance. The source validator correctly allows `operation` only on the `database_roundtrip` assertion.
- The failed run remains terminal and is not retried. The customer review revision remains unapproved.

## Research / references used

- Safe hosted diagnostics for run `4560c750-46d4-4546-9616-3f784cd1cbf7` via authenticated `GET /api/v1/generated-plan-runs/{run_id}`.
- `apps/api/src/davdeploy/generated_deployment_contract.py`: `DatabaseRoundTripAssertion.operation` is the only declared operation field.
- `apps/api/src/davdeploy/terraform_generation.py`: `_validation_guidance`, `_UNKNOWN_HEALTH_FIELD_GUIDANCE`, and `NovaTerraformGenerationFailed` feedback allowlist.

## Work planned for the PR

- Add fixed, value-free guidance for an extra `health_assertions[*].operation` field: retain it only for `database_roundtrip`; remove it from other assertion kinds while preserving their kinds and checks.
- Keep schema validation strict and add regression coverage proving both repeated errors receive the guidance without echoing model values.
- Advance the prompt version to v89 and update current version assertions.
- Correct PR #637's final ticket/evidence status with the successful final-head checks and merge record.

## Acceptance criteria

- The operation-field guidance is attached to each extra-field error under the canonical health assertion path. — Pending
- The guidance accurately preserves `database_roundtrip` and rejects operation on other kinds. — Pending
- Focused tests, Ruff, full verification, and doc conventions pass. — Pending
- Current final-head CI passes before merge. — Pending
- One later post-release plan-only request reaches an inspectable, valid, costed, policy-checked saved plan. — Pending; this PR alone cannot establish it.

## Acceptance status

- The operation-field guidance is attached to each extra-field error under the canonical health assertion path. — Met; regression covers two repeated errors and verifies the safe failure object retains the guidance.
- The guidance accurately preserves `database_roundtrip` and rejects operation on other kinds. — Met; strict validation remains unchanged, and feedback says to remove the field from other kinds without weakening health checks.
- Focused tests, Ruff, full verification, and doc conventions pass. — Local code checks pass: 154 focused tests, 2,266 full tests, Ruff, Actions configuration, OpenAPI snapshot, Compose config, and diff/doc conventions. One existing Starlette/httpx deprecation warning.
- Current final-head CI passes before merge. — Met; run `47163367559` passed all seven jobs.
- One later post-release plan-only request reaches an inspectable, valid, costed, policy-checked saved plan. — Pending; follow-up PR #639 addresses the next hosted feedback.

## Tests / validation performed

`PYTHONPATH=apps/api/src .../.venv-pr399/bin/python -m pytest -q tests/test_terraform_generation.py` — 154 passed. `make verify VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,266 passed, Ruff, Actions configuration, OpenAPI, and Compose config passed. `GITHUB_PR_NUMBER=638 .../.venv-pr399/bin/python scripts/check_doc_conventions.py` — passed. One existing Starlette/httpx deprecation warning.

## Evidence files produced

- `docs/test/test638.md`.
- Corrected PR #637 ticket and evidence records.

## Boundaries

- Do not retry run `4560c750-46d4-4546-9616-3f784cd1cbf7`.
- Do not relax the typed contract or remove required health assertions.
- Keep the customer review decision null. No customer approval, apply, or destroy.
- No AWS resources are created or modified by this source change.

## Follow-up work

PR #638 merged as `178506e85eb660ab332040f0f26267968f3b5903`. Merged-main CI `47164339015` passed all seven jobs. Protected plan `47165454545` and exact saved-plan apply `47166914343` succeeded; six Lambda hashes matched the versioned release package, migrations succeeded, and `/healthz` returned 200.

The post-v89 request `3a72584a-f8ea-4f66-a094-14673060b7af` produced no proposal or artifact. Safe diagnostics reported provider unavailable after five attempts/four retries and combined missing-rationale plus resource ID/name pattern failures. The uncertain attempt was explicitly abandoned using `reconcile-generation`; it was not retried. Follow-up PR #639 adds combined repair guidance and advances the prompt to v90. A later same-digest plan-only request remains required; the customer decision remains null.
