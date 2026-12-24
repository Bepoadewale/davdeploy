# ticket758: preflight the customer apply role against the whole plan before approval

PR: https://github.com/Bepoadewale/davdeploy/pull/758
Branch: `feat/nova-permission-preflight`

## Problem / goal

Customers should go from choosing a workload straight to one successful deploy. Today the customer role is checked against the plan's permission scope only inside the apply build, when the credential broker issues credentials. A gap is found after the customer approves and presses Deploy. The check also stopped at the first denied permission, so fixing gaps one at a time took repeated attempts.

## Current repo state

- `main` at `7bab778` (after #757).

## Research / references used

- `runner_credentials`: apply-time `verify_apply_role`.
- `verify_nova_apply_role_profile`: stops at the first denial.
- `generated_plan_artifact_detail` / `approve_generated_plan_artifact`: the approval blockers.

## Work planned for the PR

- **One-pass gap reporting.** The verifier simulates every probe and raises `NovaApplyPermissionGapError` listing all missing `{action, resource, decision}`. An outdated role policy raises `NovaApplyRoleOutdatedError`, naming the actions one stack update adds.
- **`POST /api/v1/generated-plan-artifacts/{id}/permission-preflight`.** Read-only. It checks the customer apply role against the artifact's exact session policy and records the result in the new `generated_plan_permission_preflights` table, because artifacts are immutable. Results are `PASSED`, `PERMISSION_GAP` (every gap), `ROLE_UPDATE_REQUIRED` (with the stack name and current template URL) or `UNVERIFIABLE`.
- **Automatic.** The worker runs the preflight as soon as a plan build reconciles to `PLAN_READY_REVIEW_ONLY` (when exact-plan apply is enabled), so the result is waiting at review. It is best effort and never fails reconciliation.
- **Approval gate.** For artifacts with a customer apply scope, the detail view shows `permission_preflight` plus a blocker (`PERMISSION_PREFLIGHT_REQUIRED`, `PERMISSION_PREFLIGHT_FAILED` or `ROLE_UPDATE_REQUIRED`), and approval refuses until a preflight has passed. The pass must cover the same session policy digest, scope version and role profile version, and be under 24 hours old. Artifacts without an apply scope are not gated.

## Acceptance criteria

- [x] Tests: the required blocker; a pass that checks the exact policy; every gap reported; a role update named; AWS failures recorded and not raised; expiry and version keying; ungated plans; the automatic run and its failure isolation; the verifier collects every denial.
- [ ] PR-head CI passes.
- [ ] A hosted plan shows a passing preflight at review.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,658 passed), `make lint`, `pyright` and `make openapi-check`.

## Evidence files produced

- `docs/tickets/ticket758.md`

## Boundaries

- The broker still re-verifies at apply. Preflight adds a check; it replaces none.
- Simulation cannot see every indirect AWS call. The observed-permission contract from certification runs is the follow-up that closes that.

## Follow-up work

- Turn CloudTrail from certified runs into an automated permission contract per workload shape.
- A control-plane Terraform role contract.
