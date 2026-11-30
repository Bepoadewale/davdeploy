# test603 — Nova RDS security-group reference feedback

Date: 2026-11-30

Execution type: Authenticated hosted Nova plan-only generation; source/proposal
validation failed before CodeBuild and Terraform.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation input; source contents were not
retrieved.

Commit: implementation commit pending.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

The hosted generation run failed before CodeBuild/Terraform. No plan artifact,
Terraform plan, or customer workload resource was created.

## Commands executed

- Signed in through the DavDeploy CLI using the existing human workspace
  account and its required TOTP.
- Read the workspace profile, source plan, prior revision, and new review state.
- Created and submitted review revision
  `38a9e049-cffb-4dba-b669-b4e685d76a53` for source plan
  `17caa57d-a5f1-4ab9-9f30-9eb1179789cb`.
- Submitted exactly one generated-plan run
  `10b05dbd-5484-4b15-a6a5-eb01599d581c` with the matching content digest and a
  fresh idempotency key.
- Read only the run status and fixed allowlisted generation diagnostics.

## Observed result

- Revision state is `SUBMITTED`, its content digest is
  `fd5fe3df754750cbb62ab06c4d41c125d0aa3c12bb7304917f5ed3905f272d14`,
  `decision=null`, and execution is `UNEXECUTED_APPROVAL_ONLY`.
- Run `10b05dbd-5484-4b15-a6a5-eb01599d581c` failed terminally with
  `NOVA_GENERATION_FAILED`, prompt `terraform-nova2-contract-v59`, two attempts,
  one repair, 19,387 input tokens, 7,203 output tokens, 57,951 ms, and unknown
  cost.
- Safe validator feedback: `unknown_reference_output`; target type
  `aws_security_group`, consumer type `aws_rds_cluster`, categories network and
  database, and reference field category `other`. The security-group target did
  not declare the referenced output.
- No Nova proposal, raw model output, plan artifact, saved plan, or state was
  retrieved. No Terraform build or workload execution occurred.

## Teardown

No cloud workload resources were created; no teardown was needed. Preserve the
failed run and submitted unapproved review as audit evidence.

## Final boundary

This failed plan-only generation does not prove a valid saved plan, customer
deployment, GPU readiness, or lifecycle certification.
