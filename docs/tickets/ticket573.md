# ticket573 — Normalize one unambiguous managed RDS secret reference

PR: #573
Branch: `fix/nova-canonical-rds-reference-573`

## Problem / goal

The deployed v32 hosted Nova plan-only attempt failed before Terraform planning
with sanitized `unknown_reference_output` feedback after one bounded repair.
For the synthetic first-application intent, the only supported
`secret_reference` output is the AWS-managed RDS master secret ARN. Extend the
existing normalizer to canonicalize that output path only when the proposal
contains one RDS database and one Lambda secret-ARN consumer that already
references that exact database with `value_type=secret_reference`. Preserve
strict validation for ambiguous or mismatched references.

## Current repo state

- Backend `main` is PR #572 merge `2b0d8e8a53f0adfe26d5180ab7e03404be0ec48a`.
- Prompt version `terraform-nova2-contract-v32` is deployed.
- Hosted run `c5d6c546-5ac5-43c3-a907-a2c389caad7f` failed as
  `NOVA_GENERATION_FAILED` / `proposal_invalid`, with two attempts and one
  repair. Sanitized feedback reports `unknown_reference_output`; no Terraform
  plan artifact or customer resources were created.
- The submitted customer revision remains unapproved. No review decision,
  apply, destroy, or certification occurred.

## Research / references used

- `apps/api/src/davdeploy/nova_contract_generation.py` existing managed-RDS
  secret normalization, which already maps one literal Lambda secret-ARN
  consumer to the unique AWS-managed RDS master secret.
- `apps/api/src/davdeploy/generated_deployment_contract.py` strict checks for
  declared outputs, matching reference types, and the only supported managed
  RDS secret output path.
- `apps/api/src/davdeploy/terraform_generation.py` fixed
  `unknown_reference_output` repair guidance and bounded validation loop.
- Hosted run `c5d6c546-5ac5-43c3-a907-a2c389caad7f` sanitized diagnostics;
  raw proposal content was not requested or retrieved.

## Work planned for the PR

- Extend only the existing managed RDS secret reference normalizer for the
  bounded typed-reference shape described above.
- Keep identity, output type, secret location, and resource uniqueness checks
  strict; leave unsupported shapes unchanged for normal validation to reject.
- Add synthetic regressions for canonicalization and fail-closed boundaries.
- Record CI and post-deployment plan-only outcome without claiming workload
  execution.

## Acceptance criteria

- [x] Only one exact supported typed RDS-to-Lambda secret reference is
      normalized to the canonical provider output path.
- [x] Wrong target, wrong type, multiple databases/consumers, and unrelated
      secret paths remain unchanged and fail normal contract validation.
- [x] Focused tests, full verification, documentation checks, and required CI
      pass; no manual local clean-room stack is run.
- [ ] One fresh post-deployment hosted plan-only result is recorded while the
      customer revision remains unapproved and no workload is applied/destroyed.

## Acceptance status

The normalization is limited to an undeclared output on a typed secret
reference already targeting the single RDS resource from the single Lambda
`*_SECRET_ARN` variable. Synthetic regression tests and full local verification
pass. Implementation-head CI run `46175200469` passed all seven checks and automated
review found no findings for implementation head `6fbec8a`. CI run
`46175678542` passed all seven checks for evidence head `08dd7df`; deployment
and the next hosted plan-only result remain pending.

## Validation and evidence

Hosted v32 failure and local verification are recorded in
`docs/test/test573.md`. GitHub Actions, review, deployment, and one
post-deployment hosted plan-only request remain pending.

## Tests / validation performed

- Focused generation/review/run suites: 176 passed.
- Full `make verify`: 2,120 passed; Ruff, Actions configuration, OpenAPI, and
  Compose syntax passed.
- Documentation conventions and `git diff --check` passed.
- CI run `46175200469` passed all seven checks; automated review found no
  findings at implementation head `6fbec8a`.
- Updated evidence head `08dd7df` passed all seven checks in run
  `46175678542`; no local Compose stack was started.
- No manual local clean-room stack was started.

## Evidence files produced

- `docs/test/test573.md`

## Boundaries

No raw model output, secret value, credential, Terraform state, saved-plan
value, customer approval, AWS workload apply, destroy, or certification will be
retrieved or performed for this change. The hosted control plane remains
protected and only receives its normal reviewed source release.

## Follow-up work

If a valid review-only plan is produced, inspect only its sanitized/value-free
summary and continue with the first missing hosted application gate. A plan
alone does not prove approved apply, application behavior, recovery, or cleanup.
