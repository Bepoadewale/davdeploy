# test584 — Nova secret-reference placement

Date: 2026-11-29
Execution type: Hosted Nova plan-only attempt and synthetic repair tests
Customer repository: `Bepoadewale/davdeploy`
Commit: PR #584 branch `fix/nova-secret-reference-placement-584` (based on deployed main `54fe1a64a54869448343496a26c306f9e34e9c18`)
AWS account: `654654474502` (same-account customer isolation)
AWS region: `us-east-1`

## Resources created

None. The pre-PR v42 run failed during Nova proposal generation before CodeBuild,
artifact creation, or Terraform planning. No customer workload resource was
created or changed.

## Commands executed

- Authenticated CLI access was verified through the existing saved session.
- Created and submitted fresh review-only revision
  `1c8872da-b94f-49d0-a06a-f5e1eaa09ec1` for source plan
  `539f558d-16cf-4359-921a-9205a7e81bfe`; digest remained
  `fb7384977baea8ff63b83d19be71ff5e0fcd54d45b19466a4f79a9722779cd4e`.
- Queued v42 plan-only run `952553d4-b492-4615-b15c-bb99481adfd6`.
- Retrieved only bounded safe run diagnostics; no raw proposal, saved-plan bytes,
  Terraform state, or secret values were retrieved.
- Focused generation tests passed: 96 tests. Full `make verify` passed: 2,140
  tests, Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax.
  Documentation conventions and diff checks passed. Implementation-head PR CI
  run `46274038381` passed all seven checks, including hosted `local-e2e`;
  automated review found no findings on commit `32e32b7d`. The final evidence-head
  CI run `46274482266` also passed all seven checks on `313470df`. The
  post-deployment v43 run remains pending.

## Observed result

Run `952553d4-b492-4615-b15c-bb99481adfd6` failed with
`NOVA_GENERATION_FAILED` / `proposal_invalid`, prompt
`terraform-nova2-contract-v42`, and safe issue `invalid_secret_reference_location`.
The validator required the typed reference to appear only at
`environment[0].variables.<NAME>_SECRET_ARN`. No artifact, Terraform plan,
approval, or customer workload operation occurred. The revision remains
`SUBMITTED`, decision null, and `UNEXECUTED_APPROVAL_ONLY`.

## Teardown

None required; no customer AWS resources were created.

## Final boundary

This is evidence of a hosted plan-only generation failure and local synthetic
repair work, not a customer deployment or certification. The v43 result remains
pending; any eventual exact costed plan must be shown to the user for approval
before customer apply.

### Post-deployment v43 attempt

After PR #584 merge `1025813d03b8641834da235f4e3035cc6912c1a3` was deployed
with protected plan `46275820921` and apply `46276394279`, a fresh unapproved
revision `d254f683-9fa5-4634-8e1f-bb506b865eba` was submitted with the same
workload digest. Run `acfdd808-8d2a-4696-8882-f3470de1a20a` failed with the same
`invalid_secret_reference_location` / `lambda_other_argument` issue after two
attempts (one repair), using prompt `terraform-nova2-contract-v43`; it consumed
17,085 input and 3,249 output tokens in 15,928 ms. The estimated cost field was
null. No artifact, CodeBuild, Terraform plan, approval, or customer AWS
resource was created. The revision remains unapproved.
