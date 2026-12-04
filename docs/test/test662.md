# test662

Date: 2026-12-04
Execution type: Hosted production generation diagnostic; review-only request
Customer repository: None; DavDeploy control plane only
Commit: Code head `a51422e4`; evidence head `076e9d21`; final evidence update pending
AWS account: 654654474502
AWS region: us-east-1

## Resources created

- No customer AWS workload resources.
- Review revision `b650cbe1-971f-4f12-979f-76ef37b3d3bb` was submitted with decision null and
  `UNEXECUTED_APPROVAL_ONLY` execution state.
- One hosted run, `46b35c73-8f67-4cf7-baaf-e39188db2095`, failed before proposal/artifact creation.

## Commands executed

- Authenticated POST to submit the review-only revision and exactly one generated-plan request.
- Read-only paginated project run history and run-detail queries; 107 historical runs were terminal
  before the new request.
- No local test suite was run.
- `git diff --check` passed for the implementation, regression coverage, and evidence updates.
- The structured-output schema intentionally omits JSON Schema `minLength` and `maxLength` because
  Bedrock rejects these unsupported constraints; typed validation still enforces the rationale
  length limit.

## Observed result

- State: `FAILED` / `NOVA_GENERATION_FAILED` / `proposal_invalid`.
- Prompt version: `terraform-nova2-contract-v107`.
- Five attempts, four retries; 72,828 input tokens, 13,150 output tokens, 114,388 ms; estimated
  cost unavailable.
- Sanitized validation feedback: four `missing` findings at `resources[*].rationale`.
- No proposal hash or artifact was created; no customer decision, approval, workload apply, or destroy
  occurred.
- The next candidate will keep rationale validation strict and improve the structured-output schema
  to make the required per-resource explanation more salient.

## CI evidence

- Run `47422310718` on head `1d5eadb8` failed `docs-conventions` on the ticket heading and failed
  Python/local end-to-end on two stale v107 prompt-version expectations plus the 7,500-byte schema
  size guard (observed size 7,629 bytes). These findings were corrected in the next candidate head.
- Cloud contracts, policy, secrets, supply chain, and Terraform security passed in that run.
- Run `47423553380` on exact head `a51422e4` passed all eight required checks: docs conventions,
  Python, local end-to-end, cloud contracts, policy, secrets, supply chain, and Terraform security.
  Python reported 2,345 passed, one existing Starlette deprecation warning, and no known
  vulnerabilities from `pip-audit`. No local test suite was run.
- Evidence link: https://github.com/Bepoadewale/davdeploy/actions/runs/47423553380
- Run `47425300272` on exact evidence head `076e9d21` also passed all eight required checks.
- Evidence link: https://github.com/Bepoadewale/davdeploy/actions/runs/47425300272

## Teardown

No customer workload resources were created; no infrastructure teardown was needed. The review
revision and failed run remain as audit evidence.

## Final boundary

This is a review-only generation diagnostic. It is not a customer approval or deployment and does
not authorize a customer decision, workload apply, or destroy.
