# test589 — Hosted Nova resource-list feedback

Date: 2026-11-30

Execution type: Real hosted Nova plan-only generation failure; no customer
workload resources were created.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation workspace; source contents were
not retrieved.

Commit: PR #589 bootstrap commit pending implementation.

Deployed baseline: PR #588 merge
`570a132e668ae6d200d21c801a97ea141315101e`.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

None. The v47 run stopped during proposal validation before CodeBuild or
Terraform planning.

## Commands executed

- Authenticated CLI check confirmed an administrator session, source plan state
  and digest; created one fresh unapproved review revision and queued one v47
  plan-only attempt.
- Read only bounded run status and sanitized generation diagnostics.

## Observed result

Run `14c518db-f5c0-48d4-bc55-9e22bccb50d3` failed with
`NOVA_GENERATION_FAILED` / `proposal_invalid` before CodeBuild/Terraform. The
only bounded diagnostic was `code=invalid`, `field=resources`, with generic
typed-contract guidance. It used two attempts/one repair, 18,087 input tokens,
1,852 output tokens, 10,252 ms; estimated cost unavailable. No artifact, plan,
approval, apply, destroy, or customer resource resulted. Do not retry v47.

## PR implementation evidence

Pending. Record focused/full verification, CI/review, deployment, and the
single v48 plan-only result here. Never include raw proposal content, plan/state
values, credentials, or signed URLs.

## Teardown

None required; no resources were created.

## Final boundary

This documents a hosted generation failure and feedback-quality change. It is
not evidence of a valid customer plan, deployment, operation, recovery, destroy,
or certification.
