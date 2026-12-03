# test640 — retain fixed combined guidance through failure sanitization

Date: 2026-12-03 UTC
Execution type: Hosted plan-only failure diagnosis plus local sanitizer regression validation; no customer workload executed
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project)
Source baseline: `91c0f26f8faacb34c8b913c27cc65114f1455208`
Commit: `e0123658` (implementation commit; documentation follows on the PR branch)
AWS account: `654654474502`
AWS region: `us-east-1`

## Resources created

None. The v90 run failed before proposal hash, CodeBuild, artifact, or Terraform plan. It did not approve, apply, or destroy the customer workload.

## Commands executed

- Authenticated safe run-detail request for `5268ba5e-cdbb-42bf-a39c-4ee283cc397e`; only fixed diagnostic fields and sanitized feedback were inspected.
- `PYTHONPATH=apps/api/src .../.venv-pr399/bin/python -m pytest -q tests/test_terraform_generation.py` — 155 passed.
- `make verify VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,267 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose config passed. One existing Starlette/httpx deprecation warning.
- `GITHUB_PR_NUMBER=640 .../.venv-pr399/bin/python scripts/check_doc_conventions.py` — passed.

## Observed result

The post-v90 request used five attempts/four retries and reported missing resource rationales plus an uncompiled managed RDS secret binding. The uncompiled-binding issue lacked guidance in persisted diagnostics. Source tracing found `_apply_combined_repair_guidance` assigns `_COMBINED_SECRET_BINDING_AND_RATIONALE_GUIDANCE`, but `NovaTerraformGenerationFailed` drops it because it is absent from `_ALLOWED_FEEDBACK_GUIDANCE`. The new v90 combined resource-guidance constant is missing from the same allowlist.

## Teardown

Not applicable; the failed request created no customer resources.

## Final boundary

This PR allowlists both fixed combined guidance strings, adds persistence regression assertions, and advances the prompt label to v91. The customer decision remains null. One post-v91 same-digest plan-only request is still required; no customer approval, apply, or destroy is part of this test.

## Post-v91 hosted follow-up

After PR #640 merged at `91de477800e51c52a94c9da0097c8b6bfb883cb5` and the exact control-plane saved plan deployed successfully, one new same-digest plan-only run `7f535ae0-a83f-4e09-a1f0-e097c23849e4` failed before proposal hash, CodeBuild, artifact, or Terraform plan. It exhausted five attempts/four retries. Safe categories identified an undeclared `aws_iam_role` output referenced by an `aws_lambda_function` with `aws_arn` type; field category was `other`. No raw model output was inspected or recorded. No customer resources were created, approved, applied, or destroyed. PR #641 adds narrowly scoped feedback for this failure; the old run must not be retried.
