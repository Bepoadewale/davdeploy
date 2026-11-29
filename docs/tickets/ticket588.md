# ticket588 — Prioritize safe secret-location and Terraform-expression repairs

PR: #588
Branch: `fix/nova-secret-expression-feedback-588`

## Problem / goal

Hosted v46 failed during Nova proposal validation with two bounded diagnostics:
an unsupported Terraform expression and a typed secret reference in an invalid
Lambda argument location. The task already describes both restrictions, but
the generic expression feedback appeared first and Nova did not repair either
issue. Make these structured corrections easier to apply together without
weakening the validator, provider schema checks, plan-access policy, or approval
boundary.

## Current repo state

- Main and deployed source: PR #587 merge
  `a66f6627aa47b8208cd675d6b1dbcfa295ef5a81`; protected apply
  `46320509665` passed, migrations completed, `/healthz` is healthy, and all
  six Lambda package hashes match the exact-SHA artifact.
- Fresh submitted review revision
  `ce345dca-b9d6-4e8b-939f-9488c40a347f` keeps digest
  `fb7384977baea8ff63b83d19be71ff5e0fcd54d45b19466a4f79a9722779cd4e`, has no
  decision, and remains `UNEXECUTED_APPROVAL_ONLY` for account
  `654654474502` in `us-east-1`.
- The single v46 plan-only run
  `b0cf8faa-0826-4fb4-8d64-8531c60829d2` failed before CodeBuild/Terraform after
  two attempts and one repair. Safe feedback: `terraform_expression` at
  `resources[*]`, and `invalid_secret_reference_location` for an
  `aws_lambda_function` reference at `lambda_other_argument`; prescribed
  destination is `environment[0].variables.DATABASE_SECRET_ARN` with the
  reference object unchanged. No artifact, plan, approval, apply, destroy, or
  customer resource resulted. Do not retry v46.
- Protected root-checkout untracked files and unrelated retained worktrees are
  untouched. This PR uses an isolated worktree.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py` sanitizes model validation
  feedback and constructs the bounded Nova task.
- `GeneratedDeploymentProposal` and its validators reject model-authored
  Terraform expressions and secret references outside the supported typed
  Lambda environment location. These checks remain authoritative.
- The repair must preserve the original secret resource/output/value type and
  use literal JSON plus typed resource references; it cannot introduce
  expressions, secrets, new resources, or broader access.

## Work planned for the PR

- Put the safe, exact secret-location correction ahead of generic expression
  feedback when both are present, while retaining all feedback entries.
- Clarify that one bounded repair must address every listed issue, keep all
  arguments literal JSON, and preserve the unchanged typed secret reference.
- Add regression coverage for combined failures and sanitized feedback order.

## Acceptance criteria

- [x] Combined expression and misplaced-secret feedback is ordered so the
  actionable secret-location issue is presented first and remains value-free.
- [x] The repair instructions require literal JSON, typed links, no expressions,
  and an unchanged reference moved only to the supported Lambda environment
  variable.
- [x] Strict validation, policy, plan access, and approval behavior are
  unchanged.
- [x] Focused tests, full `make verify`, docs conventions, all seven GitHub
  checks, and automated review pass on the implementation/evidence head.
- [x] After merge and protected deployment, one fresh unapproved v47 hosted
  plan-only run is recorded. No customer apply occurs without the user's
  decision on the exact costed plan.

## Acceptance status

- [x] Implementation commit `6b562f41` and local focused/full verification,
  documentation conventions, and diff checks.
- [x] GitHub CI run `46322408366` passed all seven checks; automated review
  found no code findings on head `a524aa70`.
- [x] Protected apply `46324375735` deployed the exact merged SHA; one fresh
  unapproved v47 plan-only result is recorded in `test588.md`.

## Validation / evidence

See `docs/test/test588.md`. Focused generation suite: 99 passed. Full
`make verify`: 2,143 passed; Ruff, Actions configuration, OpenAPI snapshot, and
Compose syntax passed. GitHub run `46322408366` passed all seven checks and
automated review found no findings on code head `a524aa70`. Protected apply
`46324375735` deployed merge `570a132e`; the fresh v47 run failed before
CodeBuild with generic `invalid` feedback at `resources`. No customer plan or
resource was produced.

## Tests / validation performed

- `PYTHONPATH=apps/api/src GITHUB_PR_NUMBER=588 /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_terraform_generation.py -q`: 99 passed.
- `GITHUB_PR_NUMBER=588 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`: 2,143 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed.
- `GITHUB_PR_NUMBER=588 python3 scripts/check_doc_conventions.py` and `git diff --check`: passed.

## Evidence files produced

- `docs/test/test588.md`

## Boundaries

This work changes Nova repair feedback only. It does not make the generation
validator permissive, approve a customer plan, apply customer resources, or
certify a workload.

## Follow-up work

Use the deployed prompt for exactly one fresh same-digest plan-only attempt.
Continue from its bounded diagnostics if it fails. If it creates a valid exact
costed plan, show the user its reviewed summary before any customer approval.
