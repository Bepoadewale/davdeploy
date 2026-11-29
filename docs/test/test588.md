# test588 — Hosted Nova secret and expression repair feedback

Date: 2026-11-30

Execution type: Hosted Nova plan-only generation failure; no customer workload
was applied.

Repository: `Bepoadewale/davdeploy`

Deployed baseline: PR #587 merge
`a66f6627aa47b8208cd675d6b1dbcfa295ef5a81`.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

None. The v46 run failed during proposal validation before CodeBuild,
Terraform planning, or customer workload changes.

## Prior hosted result

- Submitted review revision:
  `ce345dca-b9d6-4e8b-939f-9488c40a347f`; digest
  `fb7384977baea8ff63b83d19be71ff5e0fcd54d45b19466a4f79a9722779cd4e`; no
  decision; `UNEXECUTED_APPROVAL_ONLY`.
- One v46 run:
  `b0cf8faa-0826-4fb4-8d64-8531c60829d2`; two attempts, one repair, 17,987
  input tokens, 3,947 output tokens, 21,113 ms; estimated cost unavailable.
- Bounded feedback reported `terraform_expression` and
  `invalid_secret_reference_location` (`aws_lambda_function`,
  `lambda_other_argument`). The required secret destination is
  `environment[0].variables.DATABASE_SECRET_ARN`; the typed reference must be
  moved unchanged. The run produced no artifact or Terraform plan.

## PR implementation evidence

Pending. Record focused and full verification, PR CI/review, deployment, and the
single fresh v47 plan-only result here. Never include raw proposals, plan/state
values, credentials, or signed artifact URLs.

## Teardown and boundary

No teardown is needed. The v46 request did not create workload resources. This
evidence does not claim a valid costed plan, customer deployment, operation,
recovery, destroy, or certification.
