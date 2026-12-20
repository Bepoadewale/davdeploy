# ticket641 — guide Nova IAM role ARN outputs for Lambda references

Branch: `fix/nova-iam-role-arn-guidance-641`
PR: #641 (merged as `25d1380db2099307e3a0adb526e75aaaf7dd7bcd`)

## Problem / goal

The first fresh hosted request after v91 failed during Nova proposal generation. Safe diagnostics identified an `aws_iam_role` target, an `aws_lambda_function` consumer, an `aws_arn` reference, and an undeclared output, but only generic feedback survived. This PR will add narrow schema-backed feedback for that exact pair so Nova can declare and reference the role ARN correctly without changing the architecture.

## Current repo state

- Backend main is `91de477800e51c52a94c9da0097c8b6bfb883cb5` (PR #640).
- Hosted run `7f535ae0-a83f-4e09-a1f0-e097c23849e4` failed before proposal hash, CodeBuild, artifact, Terraform plan, pricing, or policy evaluation. It used prompt v91, five attempts/four retries, and returned only bounded safe categories.
- The target is `aws_iam_role`, consumer is `aws_lambda_function`, reference value category is `aws_arn`, and field category is `other`. The IAM role has no declared outputs.
- The submitted customer revision remains unapproved and unexecuted. No customer workload was applied or destroyed.

## Research / references used

- Sanitized hosted run detail for `7f535ae0-a83f-4e09-a1f0-e097c23849e4`.
- `terraform_generation.py` unknown-output category extraction, prioritization, and feedback sanitizer.
- `generated_provider_validation.py` confirms outputs and references are checked against the initialized provider schema.
- `generated_deployment_contract.py` requires an IAM role ARN reference for the managed RDS secret grant; the Lambda execution role also consumes an ARN.

## Work planned for the PR

- Classify an `aws_lambda_function.arguments.role` reference with a bounded `lambda_execution_role` field category.
- Add fixed guidance only for exact `aws_iam_role` → `aws_lambda_function` feedback where the reference type category is `aws_arn` and field category is `lambda_execution_role`.
- Instruct Nova to declare the existing role's schema-supported `arn` output as `aws_arn` and keep the Lambda reference bound to that same role and output.
- Preserve generic feedback for all other pair/type/field combinations. Keep provider schema, graph, policy, and secret binding validators fail-closed.
- Add sanitizer and repair regression tests, bump the prompt to v92, and update ticket640/test640 with the v91 hosted result.

## Acceptance criteria

- Exact IAM role ARN feedback is specific and bounded. — Met; the exact role argument category, resource types, and ARN type are required.
- Other feedback pairs retain generic guidance. — Met; regression tests cover a different resource pair and reference type.
- Focused and full local validation pass. — Met; 158 focused tests and `make verify VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` passed with 2,270 tests plus Ruff, Actions configuration, OpenAPI, and Compose checks.
- PR CI passes on final head before merge. — Met; final-head CI `47189336890` passed all 7 jobs.
- One fresh same-digest hosted request reaches an inspectable, costed, policy-checked saved plan. — Not met; the fresh v92 attempt exposed the next generator blocker.

## Tests / validation performed

`PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest -q tests/test_terraform_generation.py` — 158 passed. `make verify VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,270 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose config passed. `GITHUB_PR_NUMBER=641 /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python scripts/check_doc_conventions.py` — passed. `git diff --check` — passed. One existing Starlette/httpx deprecation warning.

## Acceptance status

- Exact IAM role ARN feedback is specific and bounded. — Met
- Other feedback pairs retain generic guidance. — Met
- Focused and full local validation pass. — Met
- CI passed 7/7 for the final implementation head `8353964273c7f452c8ce7887ffd2d0913403291c` in run `47188364951`; a documentation-only evidence commit will require final-head CI before merge. — Met for implementation head; final PR head pending
- One fresh same-digest hosted request reaches an inspectable, costed, policy-checked saved plan. — Not met; v92 failed before proposal hash, CodeBuild, artifact, pricing, policy, or Terraform planning.

## Evidence files produced

- `docs/test/test641.md`
- Updated `docs/tickets/ticket640.md` and `docs/test/test640.md`

## Boundaries

- Do not retry hosted run `7f535ae0-a83f-4e09-a1f0-e097c23849e4`.
- Keep the customer revision unapproved; no customer workload apply or destroy.

## Follow-up work

- Post-v92 same-digest plan-only run `a1b9b3d4-a8ed-4253-92fb-b14831aad894` failed after five attempts/four retries. Sanitized feedback reported two misplaced secret-reference locations, five missing resource rationales, and an uncompiled `managed_rds_secret_consumers` field; model cost was unavailable. Raw Nova output was not read and no customer workload action occurred. Do not retry this run.
- PR #642 (`docs/tickets/ticket642.md`) investigates the next blocker with fixed, value-free normalizer categories and exact binding-shape guidance. After release, make one fresh same-digest plan-only request and stop at the customer decision boundary if an artifact is produced.
