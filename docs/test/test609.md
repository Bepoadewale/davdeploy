# test609 — repeated empty Nova resource proposal

Date: 2026-11-30

Execution type: Source implementation and one hosted plan-only observation; no
customer plan approval or apply.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation scenario; source contents were
not retrieved.

Commit: Pending implementation, based on
`38d7d41abbaa1cdfb924d3a76e91761d36591572` (PR #607).

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

No customer AWS resources were created. The control-plane release was deployed
through the protected saved-plan workflow before this plan-only observation.

## Commands executed

- Protected exact-SHA plan `46499870997` and apply `46501065425` for merge SHA
  `38d7d41abbaa1cdfb924d3a76e91761d36591572`; both succeeded, including database
  migration verification.
- API `/healthz` returned HTTP 200. All six control-plane Lambda package hashes
  matched the exact versioned S3 release object.
- Created and submitted same-digest, unapproved review revision
  `4484e1c4-022a-476e-8885-a38719a56428`.
- Queued one prompt-v63 plan-only run
  `d1073952-cf33-4a42-a03c-153e179998fb`; it failed during generation before
  CodeBuild/Terraform.
- Safe hosted run diagnostics: model `us.amazon.nova-2-lite-v1:0`, prompt
  `terraform-nova2-contract-v63`, 2 attempts/1 repair, 21,337 input tokens,
  3,277 output tokens, 15,937 ms, estimated cost unavailable. The final
  allowlisted feedback was `too_short` on `resources`, issue
  `resource_count`. No raw proposal or customer repository content was read.
- Focused v64 regression selection for empty-resource feedback: 2 passed. It
  verifies the queue example is conditional on a real async requirement, keeps
  the full behavior requirement, and remains value-free. Full `make verify`
  passed 2,220 tests; Ruff, Actions configuration, OpenAPI, Compose syntax,
  documentation conventions, and `git diff --check` passed. One existing
  Starlette/httpx deprecation warning remains. Required CI and review are
  pending.

## Observed result

The hosted run is `FAILED` with `NOVA_GENERATION_FAILED`; no artifact, plan, or
customer resource was created. Safe diagnostics report prompt v63, two
attempts/one repair, `too_short` on `resources`, and the `resource_count` issue.
Estimated model cost is unavailable. The v64 fix adds one concrete resource
shape only to that feedback and does not change validators or add attempts. The
revision remains
`SUBMITTED`, `decision=null`, `UNEXECUTED_APPROVAL_ONLY`; no customer approval,
apply, or destroy occurred. Do not retry this terminal run.

## Teardown

No customer resources were created; no teardown is required.

## Final boundary

This records deployment of PR #607 and one plan-only generation attempt. It
does not establish a valid customer saved plan, hosted workload deployment,
application readiness, lifecycle certification, or GPU readiness. A customer
plan must remain unapproved until its safe exact-plan and cost evidence is
presented for the user's decision.
