# ticket619

PR: #619 — fix(nova): fall back to validated resource IDs for local names
Branch: `fix/nova-name-fallback-619`

## Problem / goal

Hosted Nova v73 failed with 12 strict `resources[*].name` pattern mismatches. Existing normalization repaired safe case, hyphen, length, and collision cases but left names containing unsupported or sensitive-looking strings unchanged. Ensure a malformed model-generated local label cannot block a valid proposal or appear in validation diagnostics.

## Current repo state

Backend `main` is `fcfdcfb8beb2999a85569e72a4f019da6710df97` (#618). Hosted v73 run `79205997-3991-48bb-baec-34c18352a13e` failed before artifact creation. The model's raw output remains uninspected.

## Research / references used

- Local source: `apps/api/src/davdeploy/nova_contract_generation.py` validates resource IDs before local-name normalization.
- Local tests: `tests/test_nova_resource_name_normalization.py` covers name pattern, collisions, and graph identity.
- Hosted diagnostics: only the failure category and aggregate count were read (`string_pattern_mismatch`, `resources[*].name`, 12 occurrences); no proposal contents were accessed.

## Work planned for the PR

- Derive a deterministic Terraform-safe local label from a validated resource ID when a string name cannot be safely slugged.
- Preserve strict handling for malformed resource structures and keep IDs and typed references unchanged.
- Add regression tests and run focused and full validation, then verify through a fresh hosted plan-only run after deploy.

## Acceptance criteria

- [x] Unsupported string labels are discarded in favor of a deterministic label based on a validated unique resource ID.
- [x] The fallback preserves the proposal's resource IDs, typed references, dependencies, health targets, and cost assumption references.
- [x] Focused and full repo validation pass.
- [ ] Merged code is deployed and confirmed on the hosted API.
- [ ] One fresh hosted plan-only run reaches a valid, costed, policy-checked saved plan without approval or execution.

## Acceptance status

Partially met. Implementation and all local validation criteria are complete; hosted follow-up remains.

## Tests / validation performed

- `pytest -q tests/test_nova_resource_name_normalization.py tests/test_terraform_generation.py` — 136 passed.
- `make VENV=/Users/adewale/Projects/davdeploy/.venv verify` — passed: 2,235 tests, Ruff, Actions configuration, OpenAPI snapshot, and Compose configuration.
- `python3 scripts/check_doc_conventions.py` — passed.
- `git diff --check` — passed.

## Evidence files produced

- This PR ticket. No customer workload evidence file is applicable; no customer workload was run.

## Boundaries

No customer plan approval, apply, destroy, or workload resource creation. No raw model proposal content is read or committed. The existing customer approval-only review remains unapproved.

## Follow-up work

After merge and deployment, make one new plan-only attempt for the same proposal revision and inspect only safe diagnostics and saved-plan metadata. Stop at the first unmet hosted acceptance gate; do not approve or execute the customer plan.
