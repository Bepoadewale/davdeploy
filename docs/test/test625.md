# test625 — hosted v79 plan-only evidence

Date: 2026-12-01
Execution type: Hosted plan-only generation failure before artifact creation
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project)
Commit: `cec11d341ffeb74d82ef8f82c945307f37be4161` (deployed control-plane release)
AWS account: `654654474502` (verified test connection; no workload operation)
AWS region: `us-east-1`

## Resources created

None. Nova generation failed before artifact creation, CodeBuild, or Terraform planning. The customer revision remains unapproved.

## Commands executed

- Deployed PR #625 using protected plan `46655363741` and exact-plan apply `46656603221`.
- Submitted fresh same-digest revision `cd9204ae-9b53-46e4-a2e8-399491d27009`; decision remained null and execution remained `UNEXECUTED_APPROVAL_ONLY`.
- Sent exactly one plan-only request; HTTP 202 accepted run `79ef72cf-0767-4d19-832e-855b7ed8ec74`, idempotency key `80820de2-d3f8-431f-b161-a5d7b36e7062`.
- Retrieved only safe run status, generation diagnostics, and sanitized validation feedback through the authenticated DavDeploy CLI session.

## Observed result

Run `79ef72cf-0767-4d19-832e-855b7ed8ec74` failed with `NOVA_GENERATION_FAILED` / `proposal_invalid` under prompt `terraform-nova2-contract-v79`. It used 5 attempts / 4 repairs, 63,855 input tokens, 14,746 output tokens, and 106,099 ms; estimated cost was unavailable. Final sanitized feedback counts were one `value_error` at `resources[*]`; two each of `missing` at `resources[*].rationale`, `.resource_id`, `.resource_type`, `.name`, and `.arguments`; and one `extra_forbidden` at `proposal`. No artifact was created, so CodeBuild, Terraform planning, cost evidence, and plan-level policy checks were not reached. No raw model output or Terraform plan/state bytes were accessed.

## Teardown

None required. No customer workload resources were created or applied.

## Final boundary

The source deployment plan remains `APPROVAL_REQUIRED`; revision `cd9204ae-9b53-46e4-a2e8-399491d27009` remains submitted, decision null, and `UNEXECUTED_APPROVAL_ONLY`. No customer approval, apply, or destroy occurred. The first hosted saved-plan gate remains unmet.
