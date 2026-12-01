# test631 — hosted v85 plan-only result

Date: 2026-12-01
Execution type: Hosted plan-only generation; no customer Terraform execution
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project)
Commit: `ed778264c3c43813540cd79f41f9df298ff778d9` (exact deployed control-plane SHA)
AWS account: `654654474502` (verified test connection; no workload operation)
AWS region: `us-east-1`

## Resources created

None. No customer artifact or infrastructure was created.

## Commands executed

Authenticated DavDeploy CLI created and submitted same-digest review revision
`387e1815-d1e5-4735-98af-de6b98c6c6e6`. One plan-only request was sent to
`POST /api/v1/customer-plan-revisions/387e1815-d1e5-4735-98af-de6b98c6c6e6/generated-plan-runs`
with a fresh idempotency key; it returned HTTP 202 as run
`6a2ad7d8-d611-4d06-af41-a86c7d384516`. Do not replay the request.

## Observed result

Run `6a2ad7d8-d611-4d06-af41-a86c7d384516` terminated as
`NOVA_GENERATION_FAILED` / `proposal_invalid` before artifact creation. Prompt
`terraform-nova2-contract-v85`; 5 attempts, 4 retries; 64,417 input and 14,938
output tokens; 80,068 ms; estimated cost unavailable.

Safe validation feedback:

- `unsupported_secret_output` at `resources[*]`: a secret output must be the exact
  RDS-managed `master_user_secret[0].secret_arn` output with
  `manage_master_user_password=true`, connected through the typed
  `managed_rds_secret_consumers` binding.
- `missing` at `resources[*].rationale` for two resources.
- `extra_forbidden` at `proposal`, now classified as
  `proposal_field_extra_unclassified` with fixed value-free guidance.

No artifact, CodeBuild/Terraform plan, price evidence, policy result, approval,
apply, or destroy was created. The saved plan acceptance gate remains unmet.

## Teardown

Not applicable. No customer workload resources were created.

## Final boundary

The revision remains `SUBMITTED`, decision `null`, and
`UNEXECUTED_APPROVAL_ONLY`. Do not approve, apply, or destroy the customer workload.
