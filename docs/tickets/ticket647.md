# ticket647 — strengthen Nova resource rationale generation

Branch: `fix/nova-v96-rationale-647`
PR: https://github.com/Bepoadewale/davdeploy/pull/647

## Problem / goal

Hosted run `2e641c0b-2f0b-4503-92a1-37d34ad4f5ff` failed proposal validation after five bounded attempts because multiple resources lacked the required `rationale`. The typed schema required the field, but its structured-tool description was empty and the prompt placed rationale guidance among many specialized repair rules. Make the field's purpose direct and prominent while preserving strict validation and customer requirements.

## Current repo state

- Main is `d7796a0da7571e2b84c46825d432a604de3d7102` (PR #646).
- Implementation candidate `b35e69fda19e5c4a01f9292be778cee7d07bf5e0` passed all seven GitHub CI jobs in run `47246092475`. Documentation head `753340dda4c9cfe58b64426810276a0da87f2879` passed all seven jobs in `47246796020`; the final evidence update is pending its own CI.
- No local test suite is run for the active Nova goal; GitHub Actions is the validation gate.

## Research / references used

- Hosted run v95 safe diagnostics and read-only Nova status ledger.
- `apps/api/src/davdeploy/terraform_generation.py`: required resource schema, initial generation task, and bounded repair feedback.
- `apps/api/src/davdeploy/generated_deployment_contract.py`: `GeneratedResource.rationale` remains required and nonempty.
- `docs/DEVELOPMENT_WORKFLOW.md`.

## Work planned for the PR

- [x] Put a concise per-resource rationale rule near the beginning of the generation task, tied to trusted required capabilities, with a bounded example.
- [x] Add an explicit rationale description to the structured tool schema.
- [x] Make missing-rationale repair feedback require every resource to name a matching required capability.
- [x] Advance prompt identity to v96 and add regression coverage for task position, schema requiredness, and schema description.
- [x] Run required GitHub CI only; fix reported CI failures through the PR.
- [ ] After merge and exact-SHA protected deployment, run the read-only preflight and at most one fresh plan-only hosted request; update evidence with its terminal result.

## Acceptance criteria

- Every resource rationale remains mandatory and nonempty. — Implemented; CI passed
- Initial and repair prompts clearly tie each rationale to a trusted required capability. — Implemented; CI passed
- No model-authored rationale is synthesized or silently accepted when omitted. — Met by preserving fail-closed contract
- GitHub CI passes; no local test suite is run. — Pass, implementation head `b35e69f` / `47246092475` and documentation head `753340d` / `47246796020` (7/7 each)
- One fresh hosted request occurs only after exact-SHA deployment and clean preflight. — Pending
- No customer approval, apply, or destroy occurs. — Required boundary

## Acceptance status

- Rationale remains required and fail-closed; stronger trusted-capability guidance is implemented. — Implemented; CI passed
- GitHub CI passes on the implementation and documentation heads with no local test suite. — Pass, `47246092475` and `47246796020`, 7/7 each
- One hosted v96 request follows merge, exact-SHA deployment, and clean read-only preflight. — Pending
- No customer approval, apply, or destroy. — Required boundary

## Tests / validation performed

- No local tests, per owner instruction.
- Hosted baseline v95 outcome is recorded in `docs/test/test647.md`.
- No local test suite was run.
- CI run `47242815827` (head `c3f649b`) found Ruff import order and ticket-heading issues.
- CI run `47244104540` (head `b999ecb`) found two stale v95 assertions, the structured-schema size budget, and remaining required ticket headings. Those are corrected in the current candidate; no local tests were run.
- CI run `47245260703` (head `6f42601`) found that the existing wrapper instruction must remain first in the generation task and that test evidence requires a `Commit:` marker. Both issues are corrected in the current candidate; no local tests were run.
- Final implementation-head CI: run `47246092475`, all seven jobs passed on `b35e69fda19e5c4a01f9292be778cee7d07bf5e0`. No local tests were run.
- Documentation-head CI: run `47246796020`, all seven jobs passed on `753340dda4c9cfe58b64426810276a0da87f2879`.
- Final ticket-evidence CI and the hosted result will be recorded here and in the evidence file.

## Evidence files produced

- `docs/test/test647.md` records the v95 hosted baseline and will be updated with v96 outcome.

## Boundaries

Keep the change plan-only and fail-closed. Do not weaken requirements, synthesize rationales, approve/apply/destroy the customer workload, or replay any previous run. Stop at the customer decision boundary if a valid saved plan is produced.

## Follow-up work

- Merge only after final-head CI and review pass.
- Deploy only through the protected exact-SHA control-plane plan/apply workflow; then run preflight and one plan-only hosted request.
