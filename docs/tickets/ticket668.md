# ticket668

PR: https://github.com/Bepoadewale/davdeploy/pull/668
Branch: `fix/nova-v116-secret-binding-conflict`

## Problem / goal

The v115 hosted request failed after five attempts with sanitized credential findings in both the Lambda and inline IAM role policy, plus a conflict between the selected RDS secret binding and an existing Lambda environment value. The prior combined guidance addressed the Lambda value and environment conflict but did not cover the role-policy finding or clearly require omission of `arguments.policy` for this combined case. Add one complete fixed repair that covers all three findings together without changing the resource graph or exposing values.

## Current repo state

PR #667 merged as `fce9b575dd61d5506f87294484c7eaef91da1ee3`. Its v115 protected control-plane release and hosted request completed; the request failed before artifact or plan creation. Full sanitized run evidence is in `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md` and `docs/test/test667.md`.

The draft v116 implementation now routes `secret_field` findings from both Lambda and inline role-policy arguments, together with `lambda_bound_environment_variable_conflict`, to one combined repair. That guidance preserves existing IDs/resources, omits the selected Lambda `_SECRET_ARN` key and inline role-policy `arguments.policy`, and keeps secrets/policy content out of model-authored arguments. Contract version is v114.

## Research / references used

- Hosted run `44810fe6-ecfa-4c8f-9454-d74370329306`; prompt `terraform-nova2-contract-v113`, five attempts, four retries, terminal `NOVA_GENERATION_FAILED`.
- Sanitized feedback: two `credential_value` entries classified as `secret_field` in `aws_lambda_function` and `aws_iam_role_policy` arguments, plus `secret_consumer_binding_not_compiled` with `lambda_bound_environment_variable_conflict`.
- Existing binding normalizer and `_COMBINED_LAMBDA_SECRET_VALUE_AND_BINDING_CONFLICT_GUIDANCE` in `apps/api/src/davdeploy/terraform_generation.py`.

## Work planned for the PR

- Expand the fixed combined repair to address secret-like literals in both Lambda and role-policy arguments and the existing binding-selected environment variable conflict.
- Require one top-level `managed_rds_secret_consumers` binding with existing resource IDs and an existing `_SECRET_ARN` variable name; omit that selected key from Lambda environment variables and omit `arguments.policy` from the designated inline role policy.
- Preserve all resources, IDs, types, dependencies, references, unrelated environment values, outputs, customer requirements, and graph; never copy literals, use placeholders, or author a policy/reference.
- Add focused regression coverage verifying all three sanitized feedback entries receive the same complete guidance and no customer values or IDs appear; bump the generation contract to v114.
- Record CI, protected release, preflight, and exactly one fresh v116 hosted request.

## Acceptance criteria

- The Lambda credential, role-policy credential, and environment-binding conflict receive one actionable, fixed combined repair.
- Regression coverage proves the sanitizer preserves all three safe categories without values or IDs.
- Final PR-head and merged-main CI pass; exact commands, outcomes, and logs are reported. Pre-evidence-update PR-head run `47470570079` passed all eight required jobs; final-head CI after this documentation update and merged-main CI remain pending.
- Protected control-plane plan/apply and release verification complete; read-only preflight is clean.
- One fresh v116 request reaches an inspectable, costed, policy-checked review-only plan. No customer decision, approval, workload execution, apply, or destroy occurs.

## Acceptance status

Implementation and focused three-finding sanitizer regression are complete; `git diff --check` passed. GitHub CI, protected release, post-release preflight, and one v116 hosted request remain pending.

## Tests / validation performed

- Local test suites — intentionally not run for the active Nova hosted acceptance goal.
- `git diff --check` — passed after implementation and evidence edits.
- Extended `test_lambda_secret_value_and_bound_environment_conflict_share_one_repair` to cover the Lambda credential, role-policy credential, and binding conflict together; local test suites are intentionally not run.
- Bootstrap CI `47470130933` and implementation-head CI `47470312280` reported that the PR description lacked the required `### Commands and outcomes`, `### Relevant logs`, and `### Unverified behavior` subsections. Added those exact sections. PR-head CI run `47470570079` passed all eight required jobs: `terraform-security`, `python`, `cloud-contracts`, `secrets`, `supply-chain`, `docs-conventions`, `local-e2e`, and `policy`. Python ran `make lint && make test && .venv/bin/pip-audit`; cloud contracts ran `make terraform-validate && make kubernetes-render`; `local-e2e` ran `make bootstrap-local` on GitHub-hosted infrastructure. This evidence update requires another final-head CI run before merge.

## Evidence files produced

- `docs/tickets/ticket668.md`
- `docs/test/test668.md`
- Updated v115 evidence: `docs/test/test667.md`
- Private sanitized run ledger: `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`

## Boundaries

This work stops at a valid review-only plan. No customer decision, approval, workload execution, apply, or destroy is authorized by this ticket.

## Follow-up work

After CI, merge the correction, release through the protected control-plane workflow, repeat read-only preflight, then send exactly one fresh hosted v116 request. Never replay a terminally failed request.
