# test629 — hosted v83 plan-only evidence

Date: 2026-12-01
Execution type: Hosted plan-only generation failure; no customer Terraform execution
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project)
Commit: `12370b8308b458184f52a43d2358f4a3dbcb536a` (deployed control-plane release)
AWS account: `654654474502` (verified test connection; no workload operation)
AWS region: `us-east-1`

## Resources created

None. Nova generation did not create an artifact or start CodeBuild/Terraform. The customer
revision remains unapproved.

## Commands executed

- Merged PR #629 at `12370b8308b458184f52a43d2358f4a3dbcb536a` after all seven CI checks passed.
- Deployed that exact control-plane commit through saved plan `46695442581` and exact-plan apply
  `46697784412`. Apply verified the saved-plan checksum, completed migrations, and all six Lambda
  code hashes matched the exact versioned release package. The documented Cloudflare API edge
  health endpoint returned HTTP 200 with status `ok`.
- Created and submitted same-digest revision `5c63e834-59fc-4f6d-9fde-43af14f4f2d3`; decision
  remained null and execution remained `UNEXECUTED_APPROVAL_ONLY`.
- Sent exactly one v83 plan-only request. HTTP 202 accepted run
  `d49eb9d3-f71b-4e58-a302-dc2024a2cce2`, idempotency key
  `0c8339a8-a8ba-4c93-9f5e-69b2540ab53d`.
- Retrieved only safe run status and allowlisted validation categories through the authenticated
  CLI session. Raw model output and Terraform plan/state bytes were not accessed.

## Observed result

Run `d49eb9d3-f71b-4e58-a302-dc2024a2cce2` failed before artifact creation with
`NOVA_GENERATION_FAILED` / `proposal_invalid` under prompt `terraform-nova2-contract-v83`. It used
5 attempts / 4 retries, 65,526 input tokens, 12,422 output tokens, and 63,964 ms; estimated cost
was unavailable. Sanitized feedback contained one `extra_forbidden` at `proposal` with no fixed
wrapper category, and one `credential_value` at `resources[*].arguments` with safe category
`password_field`, location `database_password_argument`, and resource type `aws_rds_cluster`.

No artifact, CodeBuild dispatch, Terraform planning, pricing evidence, or plan-level policy
evidence was created. No customer approval, apply, or destroy occurred. Do not replay this v83
request. The first hosted saved-plan gate remains unmet.

## Teardown

None. No customer workload resources were created.

## Final boundary

The source deployment plan remains `APPROVAL_REQUIRED`; revision
`5c63e834-59fc-4f6d-9fde-43af14f4f2d3` remains submitted, decision null, and
`UNEXECUTED_APPROVAL_ONLY`. The next attempt requires a new merged and deployed prompt version.
