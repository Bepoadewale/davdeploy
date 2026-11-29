# test588 — Hosted Nova secret and expression repair feedback

Date: 2026-11-30

Execution type: Hosted Nova plan-only generation failure; no customer workload
was applied.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation workspace repository; source
contents were not retrieved.

Commit: PR #588 implementation head `6b562f41`.

Deployed baseline: PR #587 merge
`a66f6627aa47b8208cd675d6b1dbcfa295ef5a81`.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

None. The v46 run failed during proposal validation before CodeBuild,
Terraform planning, or customer workload changes.

## Prior hosted result

- Submitted review revision:
  `ce345dca-b9d6-4e8b-939f-9488c40a347f`; digest
  `fb7384977baea8ff63b83d19be71ff5e0fcd54d45b19466a4f79a9722779cd4e`; no
  decision; `UNEXECUTED_APPROVAL_ONLY`.
- One v46 run:
  `b0cf8faa-0826-4fb4-8d64-8531c60829d2`; two attempts, one repair, 17,987
  input tokens, 3,947 output tokens, 21,113 ms; estimated cost unavailable.
- Bounded feedback reported `terraform_expression` and
  `invalid_secret_reference_location` (`aws_lambda_function`,
  `lambda_other_argument`). The required secret destination is
  `environment[0].variables.DATABASE_SECRET_ARN`; the typed reference must be
  moved unchanged. The run produced no artifact or Terraform plan.

## Observed result

The v46 request failed before CodeBuild/Terraform planning with
`NOVA_GENERATION_FAILED` / `proposal_invalid`. No artifact, plan, approval,
apply, destroy, or customer workload resource resulted.

## PR implementation evidence

The implementation prioritizes only the bounded
`invalid_secret_reference_location` / `lambda_other_argument` feedback entry
ahead of the generic expression error. It preserves every sanitized feedback
entry; the generation validator, provider schema, plan policy, and approval
behavior are unchanged.

- Focused generation suite: 99 passed.
- Full `make verify`: 2,143 passed; Ruff, Actions configuration, OpenAPI
  snapshot, and Compose syntax passed.
- Documentation conventions and `git diff --check`: passed.
- GitHub Actions run `46322408366` passed all seven checks on head `a524aa70`;
  automated review completed with no findings.
- Protected deployment and one fresh v47 hosted plan-only result: pending.

Never include raw proposals, plan/state values, credentials, or signed artifact
URLs.

## Commands executed

- Authenticated, read-only CLI check of the workspace administrator, source plan
  state, and fixed digest; created and submitted one fresh unapproved review
  revision and queued one v46 plan-only request.
- Retrieved only the bounded safe run status and generation diagnostics.
- `PYTHONPATH=apps/api/src GITHUB_PR_NUMBER=588 /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_terraform_generation.py -q`: 99 passed.
- `GITHUB_PR_NUMBER=588 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`: 2,143 passed; lint, configuration, OpenAPI, and Compose syntax passed.

## Teardown and boundary

No teardown is needed. The v46 request did not create workload resources. This
evidence does not claim a valid costed plan, customer deployment, operation,
recovery, destroy, or certification.

## Final boundary

The new PR changes proposal repair feedback only. The v46 result remains a
generation failure and does not prove a hosted Terraform plan or customer
workload behavior.
