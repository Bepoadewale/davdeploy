# test624 — hosted plan-only evidence

Date: 2026-12-01
Execution type: Hosted plan-only generation failure before artifact creation (no customer workload execution)
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project)
Commit: `3e7c7ffb71d0045454beb69bbfe488395d4bcc12` (merged control-plane release)
AWS account: `654654474502` (verified test connection; no workload operation)
AWS region: `us-east-1`

## Resources created

None. Generation failed before artifact creation, CodeBuild, or customer AWS resource operations. The customer revision remains unapproved.

## Commands executed

- Deployed merged PR #624 commit `3e7c7ffb71d0045454beb69bbfe488395d4bcc12` using protected plan run `46648189975` and exact-plan apply run `46649139670`.
- Submitted fresh same-digest revision `f83dd0dd-ec06-48cb-b917-50f118d3626f`, with decision null and `UNEXECUTED_APPROVAL_ONLY`.
- Sent exactly one hosted plan-only request; HTTP 202 accepted run `1e19bdec-73b6-4392-954c-147a68ad78b9`.
- Retrieved only safe run state and diagnostics through the authenticated DavDeploy CLI session.

## Observed result

Run `1e19bdec-73b6-4392-954c-147a68ad78b9` failed with `NOVA_GENERATION_FAILED` / `proposal_invalid` under prompt `terraform-nova2-contract-v78`. It used 4 attempts / 3 repairs, 50,551 input tokens, 11,460 output tokens, 59,279 ms, and had no cost estimate. Final safe feedback contained one `extra_forbidden` at `proposal`. No artifact was created; CodeBuild, Terraform planning, cost, and policy checks were not reached. The source deployment plan remains `APPROVAL_REQUIRED`; revision `f83dd0dd-ec06-48cb-b917-50f118d3626f` remains decision-null and `UNEXECUTED_APPROVAL_ONLY`. No raw model output, Terraform plan/state bytes, secret, or signed URL was accessed.

## Teardown

None required. No customer workload resources were created or applied.

## Final boundary

The customer revision remains unapproved. No workload apply or destroy is permitted.
