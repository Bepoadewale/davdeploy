# test623 — hosted plan-only evidence

Date: 2026-12-01
Execution type: Hosted plan-only generation failure before CodeBuild or Terraform (no customer workload execution)
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project)
Commit: `6acfc282a4680338ba07f183f7c635791a772f99` (merged control-plane release)
AWS account: `654654474502` (verified test connection; no workload operation)
AWS region: `us-east-1`

## Resources created

None. Generation failed before CodeBuild, saved-plan creation, or customer AWS
resource operations. The customer revision remains unapproved.

## Commands executed

- Merged PR #623 at `6acfc282a4680338ba07f183f7c635791a772f99` after required
  CI passed; deployed that exact SHA through protected Terraform plan run
  `46640838193` and exact-plan apply run `46642065541`.
- Submitted fresh same-digest revision
  `d2a82d19-af5f-474b-8553-4aabd948855c` with decision unset and
  `UNEXECUTED_APPROVAL_ONLY`.
- Sent exactly one hosted plan-only request; HTTP 202 accepted run
  `3f330fdf-5bd5-41cf-9535-783ebb73d775`.
- Retrieved only safe run status and generation diagnostics through the
  authenticated DavDeploy CLI session.

## Observed result

Run `3f330fdf-5bd5-41cf-9535-783ebb73d775` failed with
`NOVA_GENERATION_FAILED` / `proposal_invalid` under prompt
`terraform-nova2-contract-v77`. It used 3 attempts / 2 repairs, 38,064 input
tokens, 7,210 output tokens, 40,713 ms, and had no cost estimate. Final safe
feedback counts: one `value_error` at `resources[*]` and one `extra_forbidden`
at `proposal`. No artifact was created; policy and cost checks were not reached.
The source deployment plan remains `APPROVAL_REQUIRED`; revision
`d2a82d19-af5f-474b-8553-4aabd948855c` remains decision-null and
`UNEXECUTED_APPROVAL_ONLY`. No raw model output, Terraform plan/state bytes,
secret, or signed URL was accessed.

## Teardown

None required. No customer workload resources were created or applied.

## Final boundary

The customer revision remains unapproved. No workload apply or destroy is
permitted.
