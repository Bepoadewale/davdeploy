# test630 — hosted v84 plan-only result

Date: 2026-12-01
Execution type: Hosted plan-only generation; no customer Terraform execution
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project)
Commit: `26a65fe8a55f899bf3b8f16a0f7889084a4e3859` (deployed control plane)
AWS account: `654654474502` (verified test connection; no workload operation)
AWS region: `us-east-1`

## Resources created

None. No customer workload resources were created, changed, or destroyed.

## Commands executed

- Authenticated CLI `GET /api/v1/me` verified the workspace administrator.
- Confirmed the source plan remained `APPROVAL_REQUIRED`, the AWS connection was
  `VERIFIED` / `PROFILE_VERIFIED`, the review revision had no decision, the admin
  DRAFT queue was empty, and the project had zero active plan runs.
- Created and submitted same-digest review revision
  `36b53b39-5050-43eb-bab0-645e319a7b05`; it remained unapproved and
  `UNEXECUTED_APPROVAL_ONLY`.
- Sent exactly one plan-only request for v84. Run:
  `08e607ed-e2e9-4461-85e1-63572db6cc74`.

## Observed result

The run terminated `FAILED` / `NOVA_GENERATION_FAILED` before artifact creation.
Safe diagnostics: prompt `terraform-nova2-contract-v84`, 5 attempts / 4 retries,
65,202 input tokens, 11,889 output tokens, 62,570 ms, estimated cost unavailable.
Validation feedback contained two `invalid_secret_reference_location` errors at
`resources[*].arguments`: `lambda_other_argument` on `aws_lambda_function` and
`non_lambda_resource` on `aws_iam_role_policy`; one `extra_forbidden` at `proposal`
had no classified issue. No raw model response was accessed.

No saved-plan artifact, CodeBuild build, Terraform plan, pricing evidence, or policy
decision was created. The accepted request must not be replayed. Customer approval,
apply, and destroy were not invoked.

## Teardown

No teardown was needed because no workload resources were created.

## Final boundary

Do not approve, apply, or destroy the customer workload.
