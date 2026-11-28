# ticket577 — Bounded Nova credential-location feedback

PR: #577
Branch: `fix/nova-credential-location-feedback-577`

## Problem / goal

The deployed v35 hosted plan-only attempt failed before Terraform planning with
sanitized `credential_value` feedback for an `aws_lambda_function`. Existing
feedback identified the credential class but did not state, in a fixed safe
category, whether the rejected value was in the Lambda environment map. Add
location feedback that helps Nova repair the typed secret reference without
revealing generated field names or values.

## Current repo state

- Backend main is PR #576 merge `8e50bb88b70f3885bc7b7fc02a3d36c1604e2b32`.
- Hosted run `651064e2-fb9e-437c-877b-bd530373d418` used prompt v35, exhausted
  two bounded attempts and one repair, and failed before Terraform planning.
- No plan artifact, customer approval, or workload mutation resulted.
- The same-digest customer revision remains unapproved and
  `UNEXECUTED_APPROVAL_ONLY`.

## Research / references used

- `generated_deployment_contract.py` identifies credential-like fields but
  intentionally does not retain their names or values in exceptions.
- `terraform_generation.py` creates bounded feedback, sanitizes diagnostics,
  and supplies the fixed RDS-managed secret reference example.
- `docs/test/test576.md` records the preceding hosted v35 failure.

## Work planned for the PR

- Derive one fixed credential location category from the in-memory proposal.
- Return only the allowlisted category and its fixed guidance to Nova and
  persisted diagnostics.
- Test environment-map detection, generic locations, and redaction of hostile
  category values.
- Keep credential validation, secret-reference locations, and execution
  permissions unchanged.

## Acceptance criteria

- [x] Credential location categories are fixed and derived only in memory.
- [x] No generated field names or values appear in feedback or diagnostics.
- [x] Strict credential and typed-secret-reference validation remains unchanged.
- [x] Focused tests, full verification, documentation checks, review, and required CI pass.
- [ ] After deployment, one fresh unapproved same-digest plan-only result is recorded.

## Acceptance status

Implementation, local verification, automated review, and required CI complete.
Protected deployment and one v36 same-digest hosted plan-only attempt remain.
No customer workload has been approved, applied, destroyed, or certified.

## Tests / validation performed

Focused generation, plan-run, and customer-review suites passed 166 tests. Full
`make verify` passed 2,124 tests, Ruff, Actions configuration, OpenAPI, and
Compose syntax. Documentation conventions and diff checks passed. See
`docs/test/test577.md` for details.

## Evidence files produced

- `docs/test/test577.md`

## Boundaries

No raw proposal, credential, plan/state value, policy relaxation, customer
approval, workload apply, destroy, or certification is part of this PR.

## Follow-up work

Deploy the exact merged SHA, then make one same-digest plan-only attempt with a
fresh submitted revision. Ask the user when an exact plan is ready for the
required customer approval decision.
