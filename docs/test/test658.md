# test658 — hosted Nova v106 acceptance evidence

Date: 2026-12-04 UTC

Execution type: hosted Nova plan-only acceptance; no customer AWS workload apply

Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project

Commit: control-plane merge SHA `a9bb77518183e9c08755270d1972bee967a00426`

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

- No customer workload resources were created. Control-plane-only release applied 8 in-place changes with 0 additions and 0 deletions/replacements; migrations completed.

## Commands executed

- GitHub Actions final PR-head run `47364740415` and merged-main run `47366170121` passed all eight jobs. Python reported 2,342 passing tests; no local tests were run.
- Protected Terraform plan `47367138678` and saved-plan apply `47368572297` succeeded for exact merge SHA. Apply verified `tfplan` checksum, changed 8 resources in place, and confirmed migrations complete.
- Release ZIP version `iY4aWFgGsEv.QKq_TwWxbjHLAuFjXRrf` was SSE-KMS encrypted; in-memory SHA-256 matched all six Active/Successful Lambda code hashes. API `/healthz` returned healthy.
- Fresh read-only preflight passed: Nova 2 Lite profile ACTIVE; both invoke actions allowed by IAM simulation; quotas 2,000 requests/minute and 8,000,000 tokens/minute; API Lambda errors/throttles were zero in the sampled post-release interval. Connection VERIFIED with no stored credentials and no deployment permission; source plan remains `APPROVAL_REQUIRED`; newest 100 plan runs were terminal FAILED.
- Fresh review revision `6cf4a4a4-4cfd-4aa7-9cca-78e53f97eb44` was submitted with decision null and execution `UNEXECUTED_APPROVAL_ONLY`.
- Exactly one request was sent with idempotency key `nova-v106-a9bb7751-6cf4a4a4-4cfd-4aa7-9cca-78e53f97eb44`.

## Observed result

- v105 run `7852f9f3-42c8-4c2a-a57a-3d9acdb3a694` failed terminally with `proposal_invalid` after five attempts. Safe feedback is recorded in `test657.md`; v105 will not be replayed.
- v106 run `0c4e2d5a-82b4-44a2-9e28-572edf9c22fb` is terminal `FAILED` / `NOVA_GENERATION_FAILED` / `proposal_invalid` after 5 attempts and 4 retries (85,748 ms; 72,817 input and 14,283 output tokens; cost unavailable).
- Safe feedback: `unknown_reference_output`, target `aws_iam_role`, consumer `aws_iam_role_policy`, field `iam_role_policy_role`, reference type `resource_name`, declared output type `aws_arn`. Earlier secret/rationale findings did not recur.
- No artifact or proposal hash was created. Output-name details were not captured, so the precise normalization precondition is unknown. Do not replay v106; v107 follow-up is PR #659.

## Teardown

- None required; no customer workload resources were created.

## Final boundary

No customer decision, approval, workload apply, or destroy occurred. The single v106 run is terminal and will not be replayed. Do not inspect or persist raw model output, customer payloads, credentials, signed URLs, saved-plan bytes, or Terraform state.
