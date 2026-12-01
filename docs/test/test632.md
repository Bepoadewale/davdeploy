# test632 — hosted v86 plan-only result

Date: 2026-12-01 UTC
Execution type: Hosted plan-only generation; no customer Terraform execution  
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project)  
Commit: control plane `dd2fdbe80f6bbf58b51b0685a59b4a853d79434b`
AWS account: `654654474502` (verified test connection; no workload operation)  
AWS region: `us-east-1`

## Resources created

None. The generation run created no proposal digest, saved-plan artifact, or
CodeBuild build. No customer workload resources were created.

## Commands executed

- Authenticated CLI preflight confirmed the source plan remained
  `APPROVAL_REQUIRED` and the AWS connection remained `VERIFIED` /
  `PROFILE_VERIFIED` for account `654654474502` and region `us-east-1`.
- Created and submitted review-only revision
  `3bd01fc9-f9b6-4509-9f27-1bc4fab45675` for the existing immutable content
  digest `0000592406b0c0ab957b4cce5ac893f2fbaa9831b0991a098ffa934054129505`.
- Issued one plan-only request, accepted as run
  `c613b7e5-8e1a-40e3-9bee-6c1602acbd8b`; did not replay it.
- Read the safe run detail and reconciled the uncertain generation using the
  product's explicit `reconcile-generation` action. The run is now
  `FAILED` / `GENERATION_ATTEMPT_ABANDONED`.

## Observed result

The run used prompt `terraform-nova2-contract-v86`, exhausted 5 attempts / 4
retries, and ended before proposal or artifact creation after the provider
response could not be confirmed. Safe diagnostics reported
`provider_unavailable`, 53,390 input tokens, 10,928 output tokens, 115,057 ms,
and unavailable estimated cost. The generation attempt was explicitly
reconciled at `2026-12-01T22:23:37Z`; no proposal digest, artifact, or build was
present. The revision remains submitted and decision-null.

The bounded validation feedback contained:

- `invalid_secret_reference_location` at `resources[*].arguments` for one
  Lambda `lambda_other_argument` and one non-Lambda resource;
- five missing `resources[*].rationale` fields; and
- `extra_forbidden` at `proposal`, safely classified as
  `proposal_field_extra_unclassified`.

No live price, Terraform policy result, or inspectable saved plan was produced.
The first hosted acceptance gate remains unmet. The v86 package has no customer
workload approval, apply, or destroy result.

## Teardown

Not applicable. No customer workload resources were created.

## Final boundary

Do not approve, apply, or destroy the customer workload. Do not replay this
accepted request. PR #633 addresses the combined secret-reference, rationale,
and proposal-envelope feedback before a new prompt version is deployed.
