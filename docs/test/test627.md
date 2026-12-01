# test627 — hosted v81 plan-only evidence

Date: 2026-12-01
Execution type: Hosted plan-only generation failure before artifact creation
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project)
Commit: `b2231f0a904e1842d0d0846fbae2b46006b1de02` (deployed control-plane release)
AWS account: `654654474502` (verified test connection; no workload operation)
AWS region: `us-east-1`

## Resources created

None. Nova generation failed before artifact creation, CodeBuild dispatch, or Terraform planning. The customer revision remains unapproved.

## Commands executed

- Deployed PR #627 through protected plan `46670726143` and exact-plan apply `46672282692`.
- Submitted fresh same-digest revision `1153017f-c4c8-4ff3-9d83-f4dc94b3e890`; decision remained null and execution remained `UNEXECUTED_APPROVAL_ONLY`.
- Sent exactly one v81 plan-only request; HTTP 202 accepted run `9421b2a4-5d32-4946-98b9-9a1c8c5f4bbc`, idempotency key `f7ffe8bb-4229-4374-b088-ace79887b49e`.
- Retrieved only safe run state and allowlisted generation diagnostics through the authenticated DavDeploy CLI session.

## Observed result

Run `9421b2a4-5d32-4946-98b9-9a1c8c5f4bbc` failed with `NOVA_GENERATION_FAILED` / `proposal_invalid` under prompt `terraform-nova2-contract-v81`. It used 5 attempts / 4 repairs, 65,507 input tokens, 14,160 output tokens, and 72,840 ms; estimated cost was unavailable. Final sanitized feedback contained one `extra_forbidden` at `proposal`; neither `proposal_wrapper_depth_exceeded` nor `proposal_wrapper_sibling_mismatch` was present. No artifact was created, so CodeBuild, Terraform planning, pricing evidence, and plan-level policy checks were not reached. Raw Nova output and Terraform plan/state bytes were not accessed.

## Teardown

None. No customer workload resources may be created by this plan-only test.

## Final boundary

The source deployment plan remains `APPROVAL_REQUIRED`; revision `1153017f-c4c8-4ff3-9d83-f4dc94b3e890` remains submitted, decision null, and `UNEXECUTED_APPROVAL_ONLY`. No customer approval, apply, or destroy occurred. The first hosted saved-plan gate remains unmet.
