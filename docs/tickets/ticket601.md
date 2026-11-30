# ticket601 — Show valid IAM role and policy reference shape to Nova

PR: #601
Branch: `fix/nova-iam-role-name-guidance-601`

## Problem / goal

PR #600 deployed prompt v58 and corrected the prior Lambda-name and API Gateway
stage-reference failures. The fresh hosted v58 run still failed before
CodeBuild/Terraform with safe `unsafe_resource_scope` feedback for
`aws_iam_role.name`, despite receiving a bounded repair message. Put a concrete
valid role-name/output/dependent-policy-reference mapping in the initial prompt
and reuse that fixed guidance for repair. Do not change validation, access
policy, IAM permissions, or customer requirements.

## Current repo state

- Backend main/control plane is PR #600 merge
  `266b2067672a7f5f3d42c949690b2531fdec509d`; merged-main CI
  `46407439477` passed all seven checks.
- Protected plan `46408246975` for that exact SHA was applyable and complete:
  0 adds, 8 updates, 0 destroys/replacements; six Lambda package updates,
  plan-only CodeBuild package update, scoped plan-role policy update, one
  existing drift update, and eight unchanged outputs. IAM action, resource,
  and condition scopes matched before/after. Hosted certification remained
  disabled.
- Protected exact-saved-plan apply `46409451145` succeeded, including database
  migration verification. `/healthz` returned HTTP 200. All six Lambdas share
  package hash `00Ex9KIkXnSMs1qmZYta+k78+tU9yvzHbJ77o6n97dc=`; the exact versioned
  release ZIP for the merged SHA matches the deployed API Lambda hash.
- The v58 source review revision
  `f5991b07-ffb4-4646-bdd8-c68cf25cd660` remains `SUBMITTED`, decision null,
  with source digest
  `fd5fe3df754750cbb62ab06c4d41c125d0aa3c12bb7304917f5ed3905f272d14`.
- Hosted v58 plan-only run `b35abd43-0302-40f3-ac0a-7c50d837dd9b` failed
  before CodeBuild/Terraform. Safe diagnostics: two attempts/one repair,
  19,048 input tokens, 4,115 output tokens, 18,484 ms, estimated cost
  unavailable; prompt v58, `plan_access_profile_mismatch`, category
  `unsafe_resource_scope`, `aws_iam_role.name`. No plan artifact or workload
  resource was created. Preserve the failure; do not retry this run.

## Research / references used

- `apps/api/src/davdeploy/nova_plan_access.py` accepts a literal IAM role name
  and scopes dependent role-policy reads through declared `name`/`id` outputs.
- `apps/api/src/davdeploy/generated_deployment_contract.py` validates typed
  references against declared outputs and adds the referenced resource to the
  graph dependency set.
- The locked AWS provider schema remains authoritative for required role and
  role-policy fields. Fixed Nova guidance does not override schema validation.

## Work planned for the PR

- Add a concrete, fixed role `arguments.name` literal and declared `name`
  output shape, with the typed role reference only on a dependent role-policy
  or attachment `role` field.
- Reuse the same fixed shape in field-specific repair guidance; bump prompt to
  v59.
- Add prompt and feedback assertions. Keep plan-access policy, validators,
  authorization, Terraform execution, and cloud configuration unchanged.
- After protected deployment verification, create one fresh same-digest
  review-only revision, confirm it is unapproved, and request one hosted v59
  plan-only run.

## Acceptance criteria

- [x] Initial prompt includes the concrete valid role and dependent reference
      mapping and clearly forbids a reference in the role's own name.
- [x] Bounded repair feedback uses the same exact guidance.
- [x] Focused/full verification, docs conventions, and diff checks pass.
- [x] Final head `56f54f514ef372eb54f7cc762315586fc68d7453` passed all seven
      checks in CI run `46413515199`; automated review found no issues.
- [ ] Exact protected deployment/migration/health/hash checks pass.
- [ ] One fresh submitted, unapproved v59 plan-only outcome is recorded.
      No workload approval, apply, destroy, or GPU certification.

## Acceptance status

- [x] PR #600 exact release and hosted v58 failure reconciled.
- [x] Concrete initial prompt and repair guidance; focused suites (193 passed)
      and full `make verify` (2,204 passed), Ruff/config/OpenAPI/Compose,
      docs conventions, and diff checks passed.
- [x] Implementation head `6e3837f6d36a955bdb307364a8f90c10c398f80d`
      passed all seven checks in CI run `46412575563`; automated review found
      no issues.
- [x] Final evidence head `56f54f514ef372eb54f7cc762315586fc68d7453` passed
      all seven checks in `46413515199`; final automated review found no issues.
- [ ] Protected release verification.
- [ ] Hosted v59 plan-only outcome.

## Tests / validation performed

Focused generation/review/run suites: 193 passed. Full `make verify`: 2,204
passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax
validation passed. Documentation conventions and `git diff --check` passed.

## Evidence files produced

- `docs/test/test601.md` preserves the exact v58 release and plan-only failure
  and will record v59 verification.

## Follow-up work

Continue to the next safe diagnostics after v59. A valid saved plan is still
required before approval or any workload apply; it must show supported
resources, safe policy/ownership, and meaningful cost evidence.

## Boundaries

- No local Compose stack. GitHub Actions hosts `local-e2e`.
- Do not retrieve raw Nova output, customer proposal, Terraform plan/state, or
  credentials. Keep only safe allowlisted diagnostics.
- Preserve all failed runs and submitted review revisions as audit evidence.
- No customer workload apply/destroy or claim of GPU readiness.
