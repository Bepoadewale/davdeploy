# test628 — hosted v82 plan-only evidence

Date: 2026-12-01
Execution type: Hosted plan-only generation failure; no customer Terraform execution
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project)
Commit: `09b13d869c3888a646e185f42a482f0e204660f8` (deployed control-plane release)
AWS account: `654654474502` (verified test connection; no workload operation)
AWS region: `us-east-1`

## Resources created

None. Nova generation did not create an artifact or start CodeBuild/Terraform. The customer
revision remains unapproved.

## Commands executed

- Merged PR #628 at `09b13d869c3888a646e185f42a482f0e204660f8` after all seven CI checks passed.
- Deployed that exact control-plane commit through saved plan `46680998618` and exact-plan apply
  `46682609935`. Apply verified the plan checksum, completed database migrations, and all six
  Lambda code hashes matched the exact versioned release package. The documented Cloudflare API
  edge health endpoint returned HTTP 200 with status `ok`.
- Created and submitted same-digest revision `a4b1c1f8-249a-44fe-bb58-2c1c5b7878f7`; decision
  remained null and execution remained `UNEXECUTED_APPROVAL_ONLY`.
- Sent exactly one v82 plan-only request. HTTP 202 accepted run
  `4d1eda2f-a2c7-46d3-ae36-83f0210c3db4`, idempotency key
  `ec145afd-b3ae-4193-82a8-9ea7c77a3efa`. The uncertain provider attempt was explicitly reconciled
  as abandoned after status inspection; it was not replayed.
- Retrieved only safe run state and fixed-category diagnostics through the authenticated CLI
  session. Raw model output and Terraform plan/state bytes were not accessed.

## Observed result

The run reached `RECONCILIATION_REQUIRED` with safe failure `provider_unavailable`, prompt
`terraform-nova2-contract-v82`, 4 attempts / 3 retries, 39,103 input tokens, 9,540 output tokens,
115,527 ms, and estimated cost unavailable. After explicit abandonment it became terminal
`FAILED` / `GENERATION_ATTEMPT_ABANDONED`. Sanitized final feedback contained one
`extra_forbidden` at `proposal` with no wrapper category, one
`invalid_secret_reference_location` at `lambda_other_argument` on `aws_lambda_function`, and one
`invalid_secret_reference_location` at `non_lambda_resource` on `aws_iam_role_policy`.

No artifact, CodeBuild dispatch, Terraform planning, pricing evidence, or plan-level policy
evidence was created. No customer approval, apply, or destroy occurred. Do not replay this v82
request. The first hosted saved-plan gate remains unmet.

## Teardown

None. No customer workload resources were created.

## Final boundary

The source deployment plan remains `APPROVAL_REQUIRED`; revision
`a4b1c1f8-249a-44fe-bb58-2c1c5b7878f7` remains submitted, decision null, and
`UNEXECUTED_APPROVAL_ONLY`. The next attempt requires a new merged and deployed prompt version.
