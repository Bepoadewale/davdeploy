# test589 — Hosted Nova resource-list feedback

Date: 2026-11-30

Execution type: Real hosted Nova plan-only generation failure; no customer
workload resources were created.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation workspace; source contents were
not retrieved.

Commit: PR #589 review-fix implementation head `55d23e4c`.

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
- `PYTHONPATH=apps/api/src GITHUB_PR_NUMBER=589 /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_terraform_generation.py -q`: 102 passed.
- `GITHUB_PR_NUMBER=589 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`: 2,146 passed; lint, config, OpenAPI, and Compose syntax passed.

## Observed result

Run `14c518db-f5c0-48d4-bc55-9e22bccb50d3` failed with
`NOVA_GENERATION_FAILED` / `proposal_invalid` before CodeBuild/Terraform. The
only bounded diagnostic was `code=invalid`, `field=resources`, with generic
typed-contract guidance. It used two attempts/one repair, 18,087 input tokens,
1,852 output tokens, 10,252 ms; estimated cost unavailable. No artifact, plan,
approval, apply, destroy, or customer resource resulted. Do not retry v47.

## PR implementation evidence

The implementation adds fixed top-level resource-array guidance and preserves
safe Pydantic list-length codes. It does not relax the contract or change
provider-schema, graph, plan-access, or approval checks.

- Focused generation suite: 103 passed.
- Full `make verify`: 2,147 passed; Ruff, Actions configuration, OpenAPI
  snapshot, and Compose syntax passed.
- Docs conventions and `git diff --check`: pass for the prior evidence head;
  rerun after this update.
- Initial CI run `46326201349` passed all seven checks. Automated review found
  that `NovaTerraformGenerationFailed` discarded the newly allowed
  `too_long`/`too_short` resource-count entries. The review-fix constructor
  permits them only for `field=resources`, issue `resource_count`, and the
  exact allowlisted guidance, with a regression test for the valid and invalid
  field cases. New-head CI and review are pending.
- Protected deployment and one fresh v48 hosted plan-only result: pending.
- Protected deployment and one fresh v48 hosted plan-only result: pending.

Never include raw proposal content, plan/state values, credentials, or signed
URLs.

## Teardown

None required; no resources were created.

## Final boundary

This documents a hosted generation failure and feedback-quality change. It is
not evidence of a valid customer plan, deployment, operation, recovery, destroy,
or certification.
