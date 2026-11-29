# test585 — Nova secret-reference repair priority

Date: 2026-11-29
Execution type: Hosted Nova plan-only retry and synthetic repair tests
Customer repository: `Bepoadewale/davdeploy`
Commit: PR #585 branch `fix/nova-secret-location-priority-585` (based on deployed main `1025813d03b8641834da235f4e3035cc6912c1a3`)
AWS account: `654654474502` (same-account customer isolation)
AWS region: `us-east-1`

## Resources created

None. The v43 attempt failed during proposal generation before CodeBuild, artifact
creation, or Terraform planning. No customer resource was created or changed.

## Commands executed

- Verified the saved CLI session and existing workspace administrator role.
- Created a fresh review-only revision for the same submitted workload digest
  and queued one v43 plan-only attempt.
- Retrieved only the bounded generation diagnostics; no raw proposal, saved-plan
  bytes, state, or secret values were retrieved.
- Focused generation tests passed: 96 tests. Full `make verify` passed: 2,140
  tests, Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax.
  Documentation conventions and diff checks passed. Implementation-head PR CI
  run `46277696126` passed all seven checks, including hosted `local-e2e`;
  automated review found no findings on commit `d81224ea`. The final
  evidence-head CI run `46278157113` also passed all seven checks on
  `a44efa06`. The one authorized v43 retry remains pending.

## Observed result

Run `acfdd808-8d2a-4696-8882-f3470de1a20a` failed with
`NOVA_GENERATION_FAILED` / `proposal_invalid`, prompt
`terraform-nova2-contract-v43`, issue `invalid_secret_reference_location`, and
category `lambda_other_argument`. The feedback required moving the unchanged
reference into `environment[0].variables.DATABASE_SECRET_ARN`, but Nova repeated
the invalid location. No artifact, Terraform plan, approval, or customer
workload operation occurred.

## Teardown

None required; no customer AWS resources were created.

## Final boundary

This is a hosted plan-only generation failure, not a customer deployment or
certification. The single retry remains pending after v44 deployment; any valid
costed plan requires user approval before customer apply.
