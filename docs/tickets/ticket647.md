# ticket647 — strengthen Nova resource rationale generation

Branch: `fix/nova-v96-rationale-647`
PR: https://github.com/Bepoadewale/davdeploy/pull/647

## Problem / goal

Hosted run `2e641c0b-2f0b-4503-92a1-37d34ad4f5ff` failed proposal validation after five bounded attempts because multiple resources lacked the required `rationale`. The typed schema required the field, but its structured-tool description was empty and the prompt placed rationale guidance among many specialized repair rules. Make the field's purpose direct and prominent while preserving strict validation and customer requirements.

## Current repo state

- Main is `d7796a0da7571e2b84c46825d432a604de3d7102` (PR #646).
- Candidate head is `c3f649b125a96b9d62b103804c69090a218d9112`; changes are confined to generation guidance, its prompt identity, regression coverage, and this ticket/evidence.
- No local test suite is run for the active Nova goal; GitHub Actions is the validation gate.

## Research / references used

- Hosted run v95 safe diagnostics and read-only Nova status ledger.
- `apps/api/src/davdeploy/terraform_generation.py`: required resource schema, initial generation task, and bounded repair feedback.
- `apps/api/src/davdeploy/generated_deployment_contract.py`: `GeneratedResource.rationale` remains required and nonempty.
- `docs/DEVELOPMENT_WORKFLOW.md`.

## Work to be done

- [x] Put a concise per-resource rationale rule at the beginning of the generation task, tied to trusted required capabilities, with a bounded example.
- [x] Add an explicit rationale description to the structured tool schema.
- [x] Make missing-rationale repair feedback require every resource to name a matching required capability.
- [x] Advance prompt identity to v96 and add regression coverage for task position, schema requiredness, and schema description.
- [ ] Run required GitHub CI only; fix any CI failures through the PR.
- [ ] After merge and exact-SHA protected deployment, run the read-only preflight and at most one fresh plan-only hosted request; update evidence with its terminal result.

## Acceptance criteria

- Every resource rationale remains mandatory and nonempty. — Implemented in candidate; CI pending
- Initial and repair prompts clearly tie each rationale to a trusted required capability. — Implemented in candidate; CI pending
- No model-authored rationale is synthesized or silently accepted when omitted. — Met by preserving fail-closed contract
- GitHub CI passes; no local test suite is run. — Pending
- One fresh hosted request occurs only after exact-SHA deployment and clean preflight. — Pending
- No customer approval, apply, or destroy occurs. — Required boundary

## Validation

- No local tests, per owner instruction.
- Hosted baseline v95 outcome is recorded in `docs/test/test647.md`.
- Initial candidate CI run `47242815827` failed in Python and `local-e2e` on Ruff import ordering and in `docs-conventions` because this heading did not use the required exact marker. Both issues are corrected in the current head; no local tests were run.
- Final-head CI and the next hosted result will be recorded here and in the evidence file.

## Boundaries and follow-up

Keep the change plan-only and fail-closed. Do not weaken requirements, synthesize rationales, approve/apply/destroy the customer workload, or replay any previous run. Stop at the customer decision boundary if a valid saved plan is produced.
