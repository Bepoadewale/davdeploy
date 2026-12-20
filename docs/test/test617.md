# test617 — Nova envelope and secret-binding feedback

Date: 2026-12-01

Execution type: Hosted Nova plan-only validation plus source implementation; no customer infrastructure execution.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation scenario; source contents were not retrieved.

Commit: `a81cbbb05e270e9bda845d8e3196ac5a38ad317d` (the deployed source for the observed run)

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

No AWS customer workload resources were created. The hosted run failed during proposal validation before CodeBuild or Terraform. No customer plan was approved, applied, or destroyed.

## Commands executed

- Confirmed hosted run `308fb6a0-3be5-4eef-962b-5ebedf95b570` is terminal `FAILED` with no artifact.
- Queried only the run's safe status and allowlisted generation diagnostics through the authenticated CLI session; no raw model output, plan, state, or token was retrieved.
- Observed prompt `terraform-nova2-contract-v71`, 2 attempts, 1 repair, 24,170 input tokens, 6,076 output tokens, 28,105 ms, and unavailable estimated cost.
- Sanitized feedback: `extra_forbidden` at `proposal`; `invalid_secret_reference_location` at `resources[*].arguments`, resource type `aws_lambda_function`, category `lambda_other_argument`.
- No customer approval, apply, or destroy occurred.
- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv/bin/python -m pytest -q tests/test_terraform_generation.py tests/test_customer_plan_review.py tests/test_nova_plan_runs.py` — 208 passed.
- `make verify PY=/Users/adewale/Projects/davdeploy/.venv/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv` — 2,235 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed.
- `GITHUB_PR_NUMBER=617 python3 scripts/check_doc_conventions.py` and `git diff --check` — passed.

## Observed result

The hosted v71 run failed terminally before CodeBuild. Sanitized feedback identifies a proposal envelope validation error and a misplaced Lambda secret reference; no saved plan exists. Offline regression coverage confirms only up to three exact single-key envelopes are unwrapped, while extra keys and excessive nesting remain rejected. Full local validation passes.

## Teardown

No workload resources were created, so no teardown is required.

## Final boundary

The submitted same-content review revision remains unapproved and unexecuted. No valid costed, policy-checked saved plan or customer workload is claimed.
