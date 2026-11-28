# ticket574 — Bounded Nova reference type mismatch feedback

PR: #574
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

## Research / references used

- `generated_deployment_contract.py` enforces declared outputs and exact type matches.
- `terraform_generation.py` owns bounded repair feedback and prompt versioning.
- `docs/test/test573.md` records the prior hosted attempt.

## Work planned for the PR

- Add allowlisted semantic categories for mismatched declared output/reference types.
- Keep identifiers, output names, argument paths and generated values out of feedback.
- Bump the Nova prompt and add synthetic fail-closed/redaction regressions.

## Acceptance criteria

- [x] Mismatch categories are derived only from an in-memory proposal and fixed allowlists.
- [x] Repair feedback contains no generated resource IDs, output names, paths, or values.
- [x] Strict mismatch rejection, bounded repair, and unknown-category fallback pass tests.
- [x] Focused tests, full verification, and documentation checks pass.
- [x] CI run `46181246173` passed all seven checks on evidence head `661e8f90`;
      automated review completed with no findings.
- [ ] Post-deployment unapproved hosted plan-only result is recorded; no workload is applied.

## Tests / validation performed

Focused suites passed (163 tests). Full `make verify` passed with 2,121 tests,
Ruff, Actions configuration, OpenAPI, and Compose configuration. Documentation
conventions and diff checks passed on the current draft contents.

## Evidence files produced

- `docs/test/test574.md`

## Boundaries

No raw model output, credential, plan value, customer approval, workload apply,
destroy, or certification is part of this PR.

## Acceptance status

The feedback now adds only fixed categories for target resource, consumer
resource, declared output type, and reference type. It is derived from the
normalized proposal in memory, capped to one safely resolved mismatch, and
sanitized against explicit category allowlists before being passed to Nova or
persisted. Unknown categories become `other`. Exact type validation remains
fail-closed. Focused tests, full verification, documentation conventions, and
diff checks pass. The implementation/evidence head passed required CI and
automated review; this documentation update still needs its merge-gate CI.
Protected deployment and hosted v33 plan-only verification remain pending.

See `docs/test/test574.md`. The hosted v32 run is not repeated; no workload
resources or customer approval/apply/destroy/certification were created.

## Follow-up work

After PR merge and the protected control-plane release, issue one fresh
unapproved hosted v33 plan-only request and record its exact outcome. Do not
apply or certify a customer workload.
