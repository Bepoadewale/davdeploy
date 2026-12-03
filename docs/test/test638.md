# test638 — typed health assertion extra-field feedback

Date: 2026-12-03 UTC
Execution type: Hosted plan-only failure observation, source validation, and protected control-plane release verification; no customer workload executed
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project)
Commit: `6f93bd3d6b359da734e204e53052c9b3f7609b28` (local regression source; hosted run source was `27d7806d73710192c669b982baef0a6f6f1c2097`)
AWS account: `654654474502`
AWS region: `us-east-1`

## Resources created

No customer workload resources. Hosted run `4560c750-46d4-4546-9616-3f784cd1cbf7` failed during proposal generation before CodeBuild, artifact creation, or Terraform planning. PR #638's protected control-plane release updated eight existing resources (zero added, zero destroyed).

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

## Follow-up hosted evidence after PR #638

- PR #638 merged as `178506e85eb660ab332040f0f26267968f3b5903`; final-head CI `47163367559` and merged-main CI `47164339015` each passed all seven jobs.
- Protected plan `47165454545` was complete/applyable with 0 adds, 8 updates, 0 destroys/replacements. Exact saved-plan apply `47166914343` verified `tfplan: OK`, applied 0 added / 8 changed / 0 destroyed, and confirmed migrations. All six Lambda packages matched the exact versioned release object; `/healthz` returned HTTP 200.
- Fresh same-digest revision `7b6095de-e960-45de-92c6-9dfc74089a36` was submitted with `decision=null`. Its sole v89 plan-only request `3a72584a-f8ea-4f66-a094-14673060b7af` produced no proposal hash, CodeBuild, artifact, or customer plan. Safe diagnostics: provider unavailable after 5 attempts / 4 retries, 52,954 input and 12,456 output tokens, 116,221 ms, cost unavailable; feedback had two missing resource rationales and invalid resource `name` and `resource_id` patterns.
- The uncertain attempt was explicitly abandoned through `reconcile-generation` and is terminal `FAILED` / `GENERATION_ATTEMPT_ABANDONED`. It was not retried. PR #639 targets combined feedback guidance and prompt v90. Customer approval/apply/destroy remain outside scope.
