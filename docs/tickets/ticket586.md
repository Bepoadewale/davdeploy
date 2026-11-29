# ticket586 — Guide exact IAM role names in plan feedback

PR: #586
Branch: `fix/nova-iam-role-name-feedback-586`

## Problem / goal

The hosted v44 retry passed the earlier secret-reference check, then failed
before CodeBuild because the fixed read-only planner could not derive an exact
same-account IAM role ARN from `aws_iam_role.name`. Current Nova feedback gives
only generic guidance. Add safe, type-and-field-specific feedback that tells
Nova to use a literal `name` for `aws_iam_role`, not `name_prefix` or an
expression, while preserving the deterministic planner and its fixed IAM scope.

## Current repo state

- Main and deployed backend source: `cb3804e0422727fef973d193d38830c4437ebb69`
  (PR #585); its protected apply `46280029306` succeeded.
- The v43 run's single retry completed under v44 and failed as
  `plan_access_profile_mismatch`, category `unsafe_resource_scope`, resource
  `aws_iam_role`, field `name`. It failed before CodeBuild/Terraform; no plan
  artifact or customer resources exist. That retry is exhausted.
- The synthetic customer revision remains unapproved. This PR will use a fresh
  revision only after deployment and will stop at a plan for human review.
- Root checkout and protected untracked files are untouched. Work is isolated
  in this PR worktree.

## Research / references used

- `apps/api/src/davdeploy/nova_plan_access.py`: `known_name` derives scoped IAM
  role ARNs only from exact literal names or a typed reference to a declared
  role name/id; arbitrary expressions and prefixes fail closed.
- `apps/api/src/davdeploy/terraform_generation.py`: bounded plan-access
  feedback is sanitized and uses fixed guidance.
- AWS IAM role API uses a role name as its resource identity. Keep all reads
  limited to the exact role ARN and retain the current fixed planner session
  policy.

## Work planned for the PR

- Add allowlisted field-specific guidance for `aws_iam_role.name` and ensure it
  is included only when the sanitized feedback labels match that exact pair.
- Explain the valid literal shape and typed-reference alternative without
  revealing rejected proposal values or weakening validation.
- Add tests for feedback content, field/resource mismatch fallback, and prompt
  safety. Keep IAM actions, ARNs, policy generation, and validators unchanged.
- Deploy the merged backend through its protected plan/apply workflow and run
  one fresh, same-digest, unapproved hosted Nova plan-only attempt; never reuse
  the exhausted v43 run.

## Acceptance criteria

- [x] Only the allowlisted `aws_iam_role.name` feedback receives exact-name
  guidance; all unknown pairs retain generic safe guidance.
- [x] The valid example uses a direct literal role `name`; `name_prefix`,
  expressions, wildcards, and arbitrary ARNs remain rejected.
- [x] IAM action lists, policy scope, and plan validators are unchanged.
- [x] Focused and full verification, docs conventions, and diff checks pass.
- [x] Required GitHub CI and automated review pass on implementation head
  `af51555beb7768aaaedc71d27597ebead4c2e246` (run `46314676917`, seven checks).
- [ ] Protected deployment identity and health are verified; one fresh hosted
  plan-only result is recorded without approval or apply.

## Acceptance status

- [x] Implementation and focused validation complete.
- [x] Automated review found no code findings on `af51555`.
- [x] Required GitHub CI passed all seven checks in run `46314676917`.
- [ ] Post-deployment hosted plan-only result recorded.

## Tests / validation performed

- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/pytest tests/test_terraform_generation.py -q`: 98 passed.
- `GITHUB_PR_NUMBER=586 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`: 2,142 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed.
- `GITHUB_PR_NUMBER=586 python3 scripts/check_doc_conventions.py` and `git diff --check` passed.
- PR #586 run `46314676917` passed all seven required checks; automated review found no code findings on the implementation head.
- No local Compose stack, AWS mutation, customer approval, or workload apply has
  been started for this PR.

## Evidence files produced

- `docs/test/test586.md` — PR validation and, after deployment, the fresh hosted
  plan-only outcome.

## Boundaries

- Do not relax the read-only plan profile, provider schema, IAM boundary,
  ownership checks, policy, or approval contract.
- Do not retry the exhausted v43 run. Do not approve or apply a customer plan.
- Preserve all existing workload and audit evidence.

## Follow-up work

- If the hosted proposal still cannot satisfy the fixed plan profile, record the
  exact safe feedback and determine whether the requested architecture has a
  safely supported shape before considering another narrowly scoped change.
- After a valid exact costed plan is available, ask the user to approve that
  specific customer plan before any customer apply.
