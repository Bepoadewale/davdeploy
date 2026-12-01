# ticket630

Branch: `fix/nova-rds-password-shape-630`
PR: #630 — normalize managed RDS cluster password shape and classify malformed proposal wrappers

## Problem / goal

The sole hosted v83 plan-only request failed before artifact creation. Safe diagnostics reported
an `extra_forbidden` at `proposal` without a fixed category, plus a literal credential field on an
`aws_rds_cluster` at `database_password_argument`. Do not infer or reproduce the raw model payload.
Add a value-free fallback for malformed proposal wrapper shapes and remove a string
`master_password` only when the proposal explicitly enables AWS-managed master credentials.
Keep strict contract validation, cost and policy checks, and customer approval/execution controls.

## Current repo state

- PR #629 merged at `12370b8308b458184f52a43d2358f4a3dbcb536a`, passed merged-main CI run
  `46694209007`, and was deployed by exact-plan control-plane apply `46697784412`.
- Draft PR #630 is open at implementation commit `9f9e7068` on
  `fix/nova-rds-password-shape-630`.
- The one v83 request `d49eb9d3-f71b-4e58-a302-dc2024a2cce2` is terminal `FAILED`; do not replay.
- Safe v83 feedback: one uncategorized `extra_forbidden` at `proposal`; one credential category
  `password_field` at `database_password_argument` for `aws_rds_cluster`. No artifact, build,
  Terraform plan, cost or policy evidence was created. No customer approval or execution occurred.
- The source plan remains `APPROVAL_REQUIRED`; its same-digest revision remains
  `UNEXECUTED_APPROVAL_ONLY`.

## Research / references used

- `docs/test/test629.md`: the sole hosted v83 safe failure and allowlisted diagnostics.
- `apps/api/src/davdeploy/terraform_generation.py`: proposal validation and trusted RDS secret
  normalization.
- `apps/api/src/davdeploy/nova_contract_generation.py`: managed-secret reference contract.

## Work planned for the PR

- [x] Add fixed `proposal_wrapper_shape_unrecognized` feedback for a non-object `proposal` child,
  with no raw values or inferred payload structure.
- [x] Add a narrowly gated RDS normalizer that removes only a string `master_password` when
  `resource_type` is `aws_rds_cluster` and `manage_master_user_password` is exactly `true`.
- [x] Leave ambiguous, disabled, unsupported, and non-string cases unchanged for strict validation.
- [x] Bump the prompt identity to v84 and add regression coverage for redaction, boundaries, and
  normal prompt repair behavior.
- [x] Record hosted v83 evidence in `docs/test/test629.md`; prepare `docs/test/test630.md` for the
  single v84 result.
- [x] Run full verification, documentation conventions, and diff checks.
- [ ] Pass final-head CI, merge, pass merged-main CI, deploy exact SHA with saved control-plane
  plan/apply, then issue exactly one fresh same-digest v84 plan-only request.

## Acceptance criteria

- [ ] Malformed proposal wrapper shape receives a fixed value-free issue and safe repair guidance.
- [ ] Only an explicitly AWS-managed RDS cluster password field is dropped; no literal value is
  retained in the normalized proposal or diagnostics.
- [ ] Strict schema, cost, policy, approval, and execution gates remain in force.
- [ ] A valid costed, policy-checked saved plan is created, or v84 terminates safely with no
  customer workload execution.

## Acceptance status

Implementation is ready on draft PR #630 at `9f9e7068`. `make verify` passed 2,252 tests, Ruff,
Actions configuration, OpenAPI, and Compose. Documentation convention and diff checks passed.
All seven final-head CI checks passed in run `46702508789` for head
`45f1b6d1d35c2ea667ec257a7720bbb8881e8545`. PR merge and hosted v84 stages remain pending.

## First unmet hosted gate

A valid, costed, policy-checked saved plan for the customer workload.

## Tests / validation performed

- `make VENV=/Users/adewale/Projects/davdeploy/.venv verify` — 2,252 passed; Ruff, Actions
  configuration, OpenAPI, and Compose passed (one existing Starlette/httpx deprecation warning).
- `python3 scripts/check_doc_conventions.py` and `git diff --check` — passed.

## Evidence files produced

- `docs/test/test629.md` records the v83 safe terminal failure.
- `docs/test/test630.md` will record the single v84 result.

## Boundaries

Do not read raw Nova output or raw Terraform plan/state. Do not replay v83. After deployment,
submit one same-digest revision and make exactly one v84 plan-only request. Do not approve, apply,
or destroy the customer workload.

## Follow-up work

Use only safe v84 diagnostics to select any next narrow correction. If an artifact is created,
inspect only allowlisted pricing, policy, workspace, and saved-plan metadata; keep customer
approval, apply, and destroy gated.
