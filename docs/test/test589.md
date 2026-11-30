# test589 — Hosted Nova resource-list feedback

Date: 2026-11-30

Execution type: Hosted Nova plan-only generation failure and protected
control-plane release; no customer workload resources were created.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation workspace; source contents were
not retrieved.

Commit: PR #589 merge `34f1f69146922017624c802ce439e0c34a9bb9bc`.

Protected plan/apply: `46328129555` / `46328942657`.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

None. The v47 and v48 runs stopped during proposal validation before CodeBuild
or Terraform planning.

## Commands executed

- Authenticated CLI check confirmed an administrator session, source plan state
  and digest; created one fresh unapproved review revision and queued one v47
  plan-only attempt.
- Read only bounded run status and sanitized generation diagnostics.
- `PYTHONPATH=apps/api/src GITHUB_PR_NUMBER=589 /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_terraform_generation.py -q`: 102 passed.
- `GITHUB_PR_NUMBER=589 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`: 2,146 passed; lint, config, OpenAPI, and Compose syntax passed.
- Final-head CI run `46326891583` passed all seven checks and fresh automated
  review of head `382b01b` found no issues. PR #589 merged; merged-main CI
  `46327608633` passed all seven checks.
- Protected exact saved-plan apply `46328942657` deployed the merge. Database
  migrations passed; `/healthz` returned `{"status":"ok","product":"davdeploy"}`.
  Six Lambda packages matched the exact-merge release ZIP hash.

## Observed result

The v47 run `14c518db-f5c0-48d4-bc55-9e22bccb50d3` failed with
`NOVA_GENERATION_FAILED` / `proposal_invalid` before CodeBuild/Terraform. The
only bounded diagnostic was `code=invalid`, `field=resources`, with generic
typed-contract guidance. It used two attempts/one repair, 18,087 input tokens,
1,852 output tokens, 10,252 ms; estimated cost unavailable. No artifact, plan,
approval, apply, destroy, or customer resource resulted. Do not retry v47.

After the PR #589 deployment, one fresh same-digest revision
`88484012-9be4-499b-9360-4531203105a6` was submitted with decision null and
execution `UNEXECUTED_APPROVAL_ONLY`; target was `654654474502/us-east-1`.
Its single v48 run `ddeec950-c547-478e-8a37-f3f29104ccc0` failed before
CodeBuild/Terraform with `code=too_short`, `field=resources`,
`issue=resource_count`, and the fixed 1–200 shape guidance. It used two
attempts/one repair, 18,197 input tokens, 1,449 output tokens; duration and
cost were unavailable in the returned safe diagnostics. No artifact, plan,
approval, apply, destroy, or customer resource resulted. Do not retry v48.

## PR implementation evidence

The implementation adds fixed top-level resource-array guidance and preserves
safe Pydantic list-length codes. It does not relax the contract or change
provider-schema, graph, plan-access, or approval checks. The v48 result showed
that the empty list needs distinct repair guidance; PR #590 handles that case.

- Focused generation suite: 103 passed.
- Full `make verify`: 2,147 passed; Ruff, Actions configuration, OpenAPI
  snapshot, and Compose syntax passed.
- Current-head docs conventions and `git diff --check` passed in CI run
  `46326891583`.
- Initial CI run `46326201349` passed all seven checks. Automated review found
  that `NovaTerraformGenerationFailed` discarded the newly allowed
  `too_long`/`too_short` resource-count entries. The review-fix constructor
  permits them only for `field=resources`, issue `resource_count`, and the
  exact allowlisted guidance, with a regression test for valid counts and
  invalid field cases. Current-head CI and review passed as documented above.
- Protected deployment `46328942657` and one fresh v48 hosted plan-only result
  are complete; see the bounded failure above. No customer workload was
  applied.

Never include raw proposal content, plan/state values, credentials, or signed
URLs.

## Teardown

None required; no resources were created.

## Final boundary

This documents a hosted generation failure and feedback-quality change. It is
not evidence of a valid customer plan, deployment, operation, recovery, destroy,
or certification.
