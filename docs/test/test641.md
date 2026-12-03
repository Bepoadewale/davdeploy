# test641 — IAM role ARN reference repair guidance

Date: 2026-12-03 UTC
Execution type: Local sanitizer regression validation and hosted plan-only failure diagnosis; no customer workload executed
Source baseline: `91de477800e51c52a94c9da0097c8b6bfb883cb5`
Commit: PR #641 implementation commit (see PR history)
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project)
AWS account: `654654474502`
AWS region: `us-east-1`

## Observed result

Run `7f535ae0-a83f-4e09-a1f0-e097c23849e4` failed before proposal hash, CodeBuild, artifact, or Terraform plan. Sanitized diagnostics reported an undeclared output for an IAM role to Lambda reference with type category `aws_arn`; five attempts/four retries exhausted this run. No customer resources were created.

## Validation

Focused generation suite: 158 passed. Full `make verify VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`: 2,270 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose config passed. The follow-up validation after narrowing the field to `lambda_execution_role` passed with the same 158 focused and 2,270 full-suite counts. Documentation convention check and `git diff --check` passed. One existing Starlette/httpx deprecation warning. GitHub Actions run `47188364951` passed all 7 checks for implementation head `8353964273c7f452c8ce7887ffd2d0913403291c`; final-head CI after this evidence update is pending.

## Resources created

None. The hosted run failed before CodeBuild or Terraform planning.

## Commands executed

`PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest -q tests/test_terraform_generation.py` — 158 passed.

`make verify VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,270 passed; lint, Actions configuration, OpenAPI, and Compose checks passed.

`GITHUB_PR_NUMBER=641 /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python scripts/check_doc_conventions.py` — passed.

## Teardown

No customer resources were created, so teardown is not applicable. Do not approve, apply, or destroy the submitted customer workload. A fresh post-release request remains plan-only and must stop at the customer decision boundary.

## Final boundary

The v92 hosted plan request failed before proposal hash or Terraform planning, as recorded below. Keep the submitted revision unapproved; do not approve, apply, or destroy the customer workload.

## Follow-up hosted result for v92

The v92 release was deployed from merged PR #641 at `25d1380db2099307e3a0adb526e75aaaf7dd7bcd`; main CI `47191341130`, protected plan `47192237378`, and exact saved-plan apply `47193481643` succeeded. A fresh review-only revision with the same content digest was submitted and one plan-only request was accepted as run `a1b9b3d4-a8ed-4253-92fb-b14831aad894`.

The run failed before proposal hash, CodeBuild, artifact, Terraform planning, pricing, or policy result. Sanitized diagnostics: prompt v92, `proposal_invalid`, five attempts/four retries, 67,473 input and 11,654 output tokens, 57,143 ms, cost unavailable. Feedback included two misplaced secret-reference locations, five missing resource rationales, and `managed_rds_secret_consumers` not compiled. No raw Nova output was read and no customer resource was created. Do not retry this run; PR #642 records the next bounded repair.
