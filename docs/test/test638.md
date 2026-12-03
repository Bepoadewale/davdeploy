# test638 — typed health assertion extra-field feedback

Date: 2026-12-03 UTC
Execution type: Hosted plan-only failure observation plus local regression validation; no customer workload executed
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project)
Commit: `6f93bd3d6b359da734e204e53052c9b3f7609b28` (local regression source; hosted run source was `27d7806d73710192c669b982baef0a6f6f1c2097`)
AWS account: `654654474502`
AWS region: `us-east-1`

## Resources created

None. Hosted run `4560c750-46d4-4546-9616-3f784cd1cbf7` failed during proposal generation before CodeBuild, artifact creation, or Terraform planning. This PR creates no AWS or workload resources.

## Commands executed

- Authenticated safe run-detail request: `GET /api/v1/generated-plan-runs/4560c750-46d4-4546-9616-3f784cd1cbf7`.
- `PYTHONPATH=apps/api/src .../.venv-pr399/bin/python -m pytest -q tests/test_terraform_generation.py` — 154 passed.
- `make verify VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,266 passed; Ruff, Actions configuration, OpenAPI snapshot, and Docker Compose configuration passed. One existing Starlette/httpx deprecation warning.
- Ruff check on all changed Python files — passed.
- `GITHUB_PR_NUMBER=638 .../.venv-pr399/bin/python scripts/check_doc_conventions.py` — passed.

## Observed result

The run ended `FAILED` / `NOVA_GENERATION_FAILED`, prompt `terraform-nova2-contract-v88`, five attempts/four retries, 67,300 input and 11,850 output tokens, 70,849 ms, cost unavailable. Sanitized feedback contained two `extra_forbidden` errors at `health_assertions[*].operation` without guidance. It produced no proposal hash, CodeBuild, artifact, Terraform plan, pricing/policy result, or customer execution.

## Teardown

Not applicable; no resources were created.

## Final boundary

The customer revision remains submitted with `decision=null`. This PR adds fixed guidance and regression coverage without weakening the typed contract. A later single hosted run after protected release is required to check whether the guidance produces a valid plan. No customer approval, apply, or destroy is part of this PR.
