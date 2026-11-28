# ticket576 — Bounded Nova plan-access profile feedback

PR: #576
Branch: `fix/nova-plan-access-feedback-576`

## Problem / goal

The hosted v34 plan-only attempt exhausted bounded generation with
`plan_access_profile_mismatch` before Terraform planning. Repair feedback
contained safe guidance but omitted the fixed validator category, so Nova had
no explicit machine-readable signal identifying whether the rejection was an
unsupported type, unsafe scope, unsafe IAM reference, or lack of a supported
resource.

## Current repo state

- Backend main is PR #575 merge `354ccb495cac9e8278dbfe3a710c1e5758f325ca`.
- Hosted run `48fce3ca-9a62-4a89-b2fd-2aa790bcac9e` used prompt v34 and failed
  before Terraform planning after two bounded attempts and one repair.
- No Terraform artifact, plan, customer resources, or approval resulted.
- The same digest review remains unapproved and execution remains
  `UNEXECUTED_APPROVAL_ONLY`.

## Research / references used

- `nova_plan_access.py` maps validator failures to a closed set of four
  model-correctable categories.
- `terraform_generation.py` creates fixed safe guidance and sanitizes feedback
  before retry, persistence, and diagnostics.
- `docs/test/test575.md` records the preceding hosted v34 result.

## Work planned for the PR

- Include the validator's fixed plan-access failure category in repair feedback.
- Allowlist the category again when sanitizing persisted diagnostics.
- Tell Nova to use the category with its fixed guidance while preserving the
  read-only access profile and trusted application requirements.
- Add tests for each category and hostile category redaction; do not change the
  validator, permissions, or execution boundary.

## Acceptance criteria

- [x] Only the four fixed categories can reach Nova feedback or persisted diagnostics.
- [x] Existing guidance and strict plan-access checks remain unchanged.
- [x] Focused tests, full verification, documentation checks, review, and required CI pass.
- [ ] After deployment, one fresh unapproved same-digest plan-only result is recorded.

## Acceptance status

Implementation, local verification, automated review, and required CI complete.
Exact merge deployment and one v35 same-digest hosted plan-only attempt remain.
No customer workload has been approved, applied, destroyed, or certified.

## Tests / validation performed

Focused generation, plan-run, and customer-review suites passed 165 tests. Full
`make verify` passed 2,123 tests, Ruff, Actions configuration, OpenAPI, and
Compose syntax. Documentation conventions and diff checks passed. See
`docs/test/test576.md` for details.

## Evidence files produced

- `docs/test/test576.md`

## Boundaries

No raw proposal, credential, plan/state value, policy relaxation, customer
approval, workload apply, destroy, or certification is part of this PR.

## Follow-up work

Deploy the exact merged SHA, then make one same-digest plan-only attempt with a
fresh submitted revision. Ask the user when an exact plan is ready for the
required customer approval decision.
