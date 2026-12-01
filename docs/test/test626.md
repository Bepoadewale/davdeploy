# test626 — hosted v80 plan-only evidence

Date: 2026-12-01
Execution type: Hosted plan-only generation failure before artifact creation
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project)
Commit: `e96503679d42fc60197406b6ddd8d0be1d66e142` (deployed control-plane release)
AWS account: `654654474502` (verified test connection; no workload operation)
AWS region: `us-east-1`

## Resources created

None. Nova generation failed before artifact creation, CodeBuild, or Terraform planning. The customer revision remains unapproved.

## Commands executed

- Deployed PR #626 using protected plan `46662635156` and exact-plan apply `46663767528`.
- Submitted fresh same-digest revision `e0c8328d-9ce9-4095-8fff-b4ce5c3cbef8`; decision remained null and execution remained `UNEXECUTED_APPROVAL_ONLY`.
- Sent exactly one plan-only request; HTTP 202 accepted run `d8c1107b-8eb7-48e7-a87d-5978f9426e3b`, idempotency key `0b84f4ff-6c7b-49b4-9f62-af3602c84284`.
- Retrieved only safe run status and allowlisted generation diagnostics through the authenticated DavDeploy CLI session.

## Observed result

Run `d8c1107b-8eb7-48e7-a87d-5978f9426e3b` failed with `NOVA_GENERATION_FAILED` / `proposal_invalid` under prompt `terraform-nova2-contract-v80`. It used 5 attempts / 4 repairs, 64,129 input tokens, 14,370 output tokens, and 88,860 ms; estimated cost was unavailable. Final sanitized feedback contained one `extra_forbidden` at `proposal`; the v79 missing-resource field errors did not recur. No artifact was created, so CodeBuild, Terraform planning, cost evidence, and plan-level policy checks were not reached. No raw model output or Terraform plan/state bytes were accessed.

## Teardown

None. No customer workload resources may be created by this plan-only test.

## Final boundary

The source deployment plan remains `APPROVAL_REQUIRED`; revision `e0c8328d-9ce9-4095-8fff-b4ce5c3cbef8` remains submitted, decision null, and `UNEXECUTED_APPROVAL_ONLY`. No customer approval, apply, or destroy occurred. The first hosted saved-plan gate remains unmet.
