# test582 — API Gateway typed-reference feedback

Date: 2026-11-29
Execution type: Hosted Nova plan-only attempt and synthetic repair tests
Customer repository: `Bepoadewale/davdeploy`
Commit: PR #582 branch `fix/nova-api-reference-feedback-582` (based on deployed main `b93e36ecad49216ad2644ea54c090d631160d4d8`)
AWS account: `654654474502` (same-account customer isolation)
AWS region: `us-east-1`

## Resources created

None. The v40 run failed before Terraform planning or CodeBuild. No customer
workload resource was created or changed.

## Commands executed

- Authenticated DavDeploy CLI sign-in through Cognito password and
  software-token MFA; workspace verification succeeded.
- Created fresh review-only revision `3f37cac0-37b3-4d5b-84f7-03a82c655e07`
  for source plan `539f558d-16cf-4359-921a-9205a7e81bfe`; source digest remained
  `fb7384977baea8ff63b83d19be71ff5e0fcd54d45b19466a4f79a9722779cd4e`.
- Queued one v40 plan-only run `f7852fed-586c-4842-b748-b50617b59669`.
- Retrieved only the API's bounded, customer-safe run diagnostics; raw proposal,
  saved-plan bytes, Terraform state, and secret values were not retrieved.
- Focused tests passed: 94 in `tests/test_terraform_generation.py`. Full
  `make verify` passed: 2,134 tests, Ruff, Actions configuration, OpenAPI
  snapshot, and Compose syntax. Documentation conventions and `git diff --check`
  passed. No local Compose stack or clean-room cycle was started.
Final evidence-head GitHub CI run `46259873874` passed all seven checks,
including hosted `local-e2e`. Automated code review found no issues on implementation commit
`092c3294ee23a88f891a38122d0c3efb8d7826b8`.

## Observed result

Revision state is `SUBMITTED`, decision is null, and execution is
`UNEXECUTED_APPROVAL_ONLY`. Run `f7852fed-586c-4842-b748-b50617b59669` failed
before CodeBuild with safe failure `proposal_invalid`, issue
`unknown_reference_output`, target/consumer categories `api`, reference type
category `aws_arn`, and declared output type categories `aws_arn,https_url`.
It used 2 generation attempts/1 repair, 16,570 input and 3,593 output tokens,
and 16,172 ms. The stored cost field was null; token-rate estimate is
`$0.01534885`, not metered. No artifact or Terraform plan exists. Do not retry
v40.

The repair test preserved the API Gateway target and consumer and replaced the
undeclared ARN reference with the API's schema-supported `id` output typed as
`resource_name`. A second test leaves the bad reference in place and confirms
that validation remains fail-closed. Synthetic tests are not represented as
hosted plan success or workload behavior. The final evidence update CI, deployment,
and fresh v41 hosted plan-only result remain pending.

## Teardown

Not applicable. No AWS customer workload resources were created.

## Final boundary

This run is a confirmed proposal-generation failure, not a plan or deployment.
No customer plan approval, apply, health certification, recovery, destroy, or
absence verification occurred. If a later run produces a valid costed plan, the
user must approve that exact plan before customer execution.
