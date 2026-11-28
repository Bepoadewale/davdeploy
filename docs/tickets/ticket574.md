# ticket574 — Bounded Nova reference type mismatch feedback

PR: pending
Branch: `fix/nova-reference-type-feedback-574`

## Problem / goal

The deployed Nova v32 generation repair can identify a typed resource-reference
output type mismatch, but its feedback does not identify the mismatch class. Add
safe, bounded type-pair categories so Nova can correct the declared reference or
report a limitation while strict contract validation remains in force.

## Current repo state

- Backend main is `e437f032c6fb1a18872c7d3089efd213f6ed75ec` (PR #573).
- Hosted v32 run `a7cc20ba-d0ad-40a0-9cfa-ce44eff38207` failed before Terraform
  planning with sanitized `reference_type_mismatch` feedback.
- No customer workload has been applied, approved, destroyed, or certified.

## Research / references

- `generated_deployment_contract.py` enforces declared outputs and exact type matches.
- `terraform_generation.py` owns bounded repair feedback and prompt versioning.
- `docs/test/test573.md` records the prior hosted attempt.

## Work planned

- Add allowlisted semantic categories for mismatched declared output/reference types.
- Keep identifiers, output names, argument paths and generated values out of feedback.
- Bump the Nova prompt and add synthetic fail-closed/redaction regressions.

## Acceptance criteria

- [ ] Mismatch categories are derived only from an in-memory proposal and fixed allowlists.
- [ ] Repair feedback contains no resource IDs, output names, paths, or values.
- [ ] Strict mismatch rejection, bounded repair, and unknown-category fallback pass tests.
- [ ] Focused tests, full verification, documentation checks, and hosted CI pass.
- [ ] Post-deployment unapproved hosted plan-only result is recorded; no workload is applied.

## Validation / evidence

Pending implementation. Runtime evidence will be recorded in `docs/test/test574.md`.

## Boundaries

No raw model output, credential, plan value, customer approval, workload apply,
destroy, or certification is part of this PR.
