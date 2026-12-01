# ticket620

PR: #620 — fix(nova): align Nova tool schema with proposal envelope
Branch: `fix/nova-proposal-tool-envelope-620`

## Problem / goal

A hosted v73 run still failed strict validation with one sanitized `extra_forbidden` field at `proposal`. Configure the structured tool schema and bounded repair instructions to use an explicit, single-field proposal envelope, then unwrap only that exact envelope before strict validation.

## Current repo state

Backend main is `70841223d92efa8527b725c3dca619e9d0521184` (#619), deployed and verified. Hosted run `91ff4514-8f9d-4a16-b3aa-2566d7c59c83` failed before artifact creation. The raw model response remains uninspected.

## Research / references used

- Local source: `terraform_generation.py` strict proposal schema and exact-duplicate-only envelope normalizer.
- Local source: `model_gateway.py` forced Bedrock tool-use request and bounded repair instruction.
- Hosted diagnostics: one allowlisted `extra_forbidden` at `proposal`; no raw output was accessed.

## Work planned for the PR

- Wrap the strict contract schema in an exact root object with one required `proposal` property.
- Align task and Bedrock tool/repair instructions with the wrapper.
- Keep unwrapping bounded and strict; reject unexpected siblings and malformed envelopes.
- Add tests for schema, tool prompt, wrapper parsing, and fail-closed cases.

## Acceptance criteria

- [x] Schema and initial/repair tool instructions agree on the exact envelope.
- [x] The accepted envelope has one `proposal` object; extra or mismatched fields fail closed.
- [x] Focused and full repository validation pass.
- [ ] Merged code is deployed and confirmed on the hosted API.
- [ ] One fresh hosted plan-only run reaches a valid, costed, policy-checked saved plan without approval or execution.

## Acceptance status

Partially met. Implementation and focused regression tests are complete; full repository validation and hosted follow-up remain.

## Tests / validation performed

- `pytest -q tests/test_terraform_generation.py tests/test_queue_and_model_gateway.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py` — 238 passed.
- `make VENV=/Users/adewale/Projects/davdeploy/.venv verify` — passed: 2,235 tests, Ruff, Actions configuration, OpenAPI snapshot, and Compose configuration.
- `python3 scripts/check_doc_conventions.py` and `git diff --check` — passed.

## Evidence files produced

- This PR ticket. No customer workload evidence is applicable.

## Boundaries

No customer plan approval, apply, destroy, or workload resource creation. No raw model proposal content is read or committed.

## Follow-up work

After merge and deployment, make at most one fresh plan-only attempt with a same-digest submitted approval-only revision. Continue only from sanitized status, cost, policy, and artifact evidence.
