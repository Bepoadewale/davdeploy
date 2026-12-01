# ticket621

PR: #621 — fix(nova): clarify proposal-only wrapper structure
Branch: `fix/nova-wrapper-root-guidance-621`

## Problem / goal

Post-deploy v74 still failed strict validation with one sanitized `extra_forbidden` at `proposal` and two `string_pattern_mismatch` findings at `resources[*].resource_id`. Clarify the forced tool's meaning and the model instructions so the root object contains only `proposal`, with every proposal field nested inside it.

## Current repo state

Backend main is `89eb229b19955b3c4971544b1dea8074f2aef8ce` (#620), deployed and verified. Hosted run `34940985-f2e0-4524-9ea9-31b45b225935` failed before artifact creation. The raw model response remains uninspected.

## Research / references used

- Local source: `model_gateway.py` forced tool request and its tool description.
- Local source: `terraform_generation.py` wrapper schema, exact envelope normalization, resource-ID validation guidance.
- Hosted diagnostics: only the aggregate counts and allowlisted fields/codes were inspected; no proposal content was accessed.

## Work planned for the PR

- Make the forced tool description explicitly require a wrapper-only root object.
- Name the proposal fields that must remain inside the nested object and reiterate that no proposal fields may be siblings.
- Preserve strict inner contract validation and reject unexpected or mismatched envelope siblings.
- Add regressions for schema, tool description, and prompt wording.

## Acceptance criteria

- [ ] Tool schema, tool description, initial instructions, and repair instructions agree on exact nesting.
- [ ] Strict contract and envelope validation remain unchanged.
- [ ] Focused and full repository validation pass.
- [ ] Merged code is deployed and confirmed on the hosted API.
- [ ] One fresh hosted plan-only run reaches a valid, costed, policy-checked saved plan without approval or execution.

## Acceptance status

In progress.

## Tests / validation performed

- Pending implementation.

## Evidence files produced

- This PR ticket. No customer workload evidence is applicable.

## Boundaries

No customer plan approval, apply, destroy, or workload resource creation. No raw model proposal content is read or committed.

## Follow-up work

After merge and deployment, make at most one fresh plan-only attempt using a same-digest submitted approval-only revision. Continue from sanitized run and artifact metadata only.
