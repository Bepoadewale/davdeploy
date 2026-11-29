# ticket585 — Prioritize and verify Nova secret-reference repair

PR: #585
Branch: `fix/nova-secret-location-priority-585`

## Problem / goal

Hosted v43 repeated the same invalid Lambda secret-reference placement after
receiving v43's explicit correction. The validator correctly failed closed,
but the repair instruction was not followed. Make this specific correction the
highest-priority action when it appears in validation feedback and require a
final scan of every Lambda argument before returning a proposal. Preserve the
resource graph, secret output, and typed-reference value.

## Current repo state

- Main and deployed source are `1025813d03b8641834da235f4e3035cc6912c1a3` (PR #584).
- Protected plan `46275820921` and apply `46276394279` succeeded; migration,
  HTTP 200 health check, and six-Lambda package consistency passed.
- Fresh v43 run `acfdd808-8d2a-4696-8882-f3470de1a20a` failed before CodeBuild
  or Terraform with `invalid_secret_reference_location` on a Lambda argument.
  Feedback required moving the unchanged reference into
  `environment[0].variables.DATABASE_SECRET_ARN`; no artifact or workload
  resources were created.
- Revision remains unapproved and `UNEXECUTED_APPROVAL_ONLY`; the root checkout
  and protected untracked files are untouched. This PR uses an isolated worktree.

## Research / references used

- AWS provider schema documents Lambda `environment.variables` as the
  environment-variable map:
  https://registry.terraform.io/providers/hashicorp/aws/6.37.0/docs/resources/lambda_function
- Repository validation only permits typed `secret_reference` values in Lambda
  environment variables with names ending `_SECRET_ARN`.
- Preserve the validator, plan-access profile, policy, approval, and execution
  behavior.

## Work planned for the PR

- Put a concise repair priority at the start of the Nova task when a
  `lambda_other_argument` secret-location error is present.
- Require scanning every Lambda argument and moving all misplaced references
  without changing their object fields, output declarations, or resource graph.
- Add regression coverage for priority placement, final-scan instruction, safe
  feedback, and a valid repaired proposal.
- Deploy through the protected exact saved-plan workflow and use the single
  remaining explicit retry of the failed v43 run after v44 is deployed.

## Acceptance criteria

- [x] The targeted correction appears before general generation guidance.
- [x] Every misplaced Lambda secret reference is addressed by a full-proposal scan; ambiguous repairs fail closed.
- [x] No output, ID, secret value, resource, validator, or policy is changed.
- [x] Focused tests, full verification, documentation checks, and diff checks pass locally.
- [x] Implementation-head GitHub CI run `46277696126` passed all seven checks;
  automated review found no findings on `d81224ea`.
- [x] Evidence-head GitHub CI run `46278157113` passed all seven checks on
  `a44efa06`.
- [ ] One post-deployment v44 plan-only result is recorded; approval/apply remain separate.

## Acceptance status

- [x] Implementation and focused validation complete.
- [x] Automated review found no code findings on implementation commit `d81224ea`.
- [x] Required GitHub CI passed on implementation and evidence heads.
- [ ] Hosted v44 retry pending.

## Tests / validation performed

- `PYTHONPATH=apps/api/src .venv-pr399/bin/pytest tests/test_terraform_generation.py -q`: 96 passed.
- `GITHUB_PR_NUMBER=585 make verify PYTHON=.venv-pr399/bin/python VENV=.venv-pr399`: 2,140 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed.
- `GITHUB_PR_NUMBER=585 python3 scripts/check_doc_conventions.py` and `git diff --check` passed.
- The v43 attempt failed during proposal generation before CodeBuild or Terraform.
- No local Compose stack, Terraform mutation, customer approval, or workload apply was started.

## Evidence files produced

- `docs/test/test584.md` — append the v43 post-deployment outcome without replacing prior evidence.
- `docs/test/test585.md` — v44 retry evidence.

## Boundaries

- Do not relax typed references, account checks, pricing, IAM policy, or approval.
- Do not approve or apply a customer workload from this PR.
- Preserve failed runs and local/AWS audit evidence.

## Follow-up work

- Inspect the one explicit v43 retry after v44 deployment. If it yields an exact,
  current, costed, policy-valid saved plan, present that plan to the user for
  approval before any workload apply.
