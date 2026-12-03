# test642 — Nova managed secret-binding diagnostics

Date: 2026-12-03 UTC
Execution type: Local regression validation and hosted plan-only failure diagnosis; no customer workload executed
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project)
Commit: PR #642 implementation head (recorded in PR history)
AWS account: `654654474502`
AWS region: `us-east-1`

## Observed result

Run `a1b9b3d4-a8ed-4253-92fb-b14831aad894` failed during Nova proposal generation before proposal hash, CodeBuild, artifact, pricing, policy, or Terraform plan. Safe feedback reported two misplaced secret-reference locations, five missing resource rationales, and the top-level `managed_rds_secret_consumers` field not compiled. Five attempts/four retries were exhausted; model cost was unavailable. Raw Nova output was not read; no customer resources were created.

## Validation

The focused regression suite passed 253 tests. Full `make verify` passed 2,280 tests, Ruff, Actions configuration, OpenAPI snapshot, and Compose config. The new local regression checks exercise the bounded rejection categories and verify that identifiers and values do not survive failure sanitization. One existing Starlette/httpx deprecation warning appeared. GitHub Actions CI run `47200744214` passed all 7 jobs for implementation head `a7ac66493a5b93ced661cdc595500d0298409601`; a final evidence-only commit requires its own final-head CI.

## Resources created

None. No CodeBuild or customer Terraform plan was started by the v92 run.

## Commands executed

- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest -q tests/test_terraform_generation.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py` — 253 passed.
- `make verify VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,280 passed and repository checks passed.

## Teardown

No customer resources were created, so teardown is not applicable.

## Final boundary

Keep the submitted customer revision unapproved. Do not retry the v92 run or apply/destroy the customer workload. The first saved-plan gate remains unmet.


## Follow-up hosted result for v93

After PR #642 merged and the exact protected control-plane release was applied, one same-digest plan-only request was accepted for fresh revision `7695ba6c-c1a5-4e1d-b671-74c5c181b123`. Run `5aeb529d-5eee-4a3c-8412-5b6bb45971f4` failed before proposal hash, CodeBuild, artifact, pricing, policy, or Terraform plan. Safe diagnostics: prompt v93, `provider_unavailable`, one attempt/no retries, zero input/output tokens, 34,581 ms, cost unavailable.

Read-only diagnosis found the Bedrock inference profile `us.amazon.nova-2-lite-v1:0` active and the worker role's simulated `bedrock:InvokeModel` permission allowed. Bedrock metrics recorded one invocation and 34,581 ms latency but no token metrics; no run-linked worker/API exception or CloudTrail data event exposed a provider error category. Raw provider messages and model output were not read. No customer resource was created. Do not retry this run; PR #643 records the safe diagnostic gap.
