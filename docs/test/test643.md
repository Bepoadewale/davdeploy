# test643 — safe Nova provider error categories

Date: 2026-12-03 UTC
Execution type: Local provider/error-sanitization regression validation and hosted plan-only failure diagnosis; no customer workload executed
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project)
Commit: PR #643 implementation head (recorded in PR history)
AWS account: `654654474502`
AWS region: `us-east-1`

## Observed result

The v93 hosted request `5aeb529d-5eee-4a3c-8412-5b6bb45971f4` failed before proposal hash, CodeBuild, artifact, pricing, policy, or Terraform planning. The safe run detail exposed `provider_unavailable` but no underlying provider category. Bedrock metrics recorded one invocation and 34,581 ms latency with no input/output token metrics. The system-defined inference profile was ACTIVE; the worker role's simulated `bedrock:InvokeModel` authorization was allowed. No run-linked worker/API exception or CloudTrail data event supplied a specific cause. Do not retry this run.

## Validation

The focused suites passed 258 tests. Full `make verify` passed 2,289 tests, Ruff, Actions configuration, OpenAPI snapshot, and Compose config. The regression tests map representative AWS SDK error codes to fixed categories, verify the safe fallback, and confirm categories survive into hosted diagnostics without exposing messages. One existing Starlette/httpx deprecation warning appeared. PR CI `47208458078` passed all 7 jobs for implementation head `b99a46c4896979ecffe64a620e1f97514a9ff5f9`; final-head CI `47209310305` passed all 7 jobs for `b842966bd98e2df9a9a1f74ab572974a875f083e`.

## Resources created

None. The failed request did not produce a proposal or start CodeBuild/Terraform.

## Commands executed

- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest -q tests/test_queue_and_model_gateway.py tests/test_terraform_generation.py tests/test_nova_plan_runs.py` — 258 passed.
- `make verify VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,289 passed with all repository checks.

## Teardown

No customer resources were created; teardown is not applicable.

## Final boundary

Keep the customer revision unapproved. Do not retry v93 or apply/destroy the customer workload. The first hosted saved-plan gate remains unmet.
