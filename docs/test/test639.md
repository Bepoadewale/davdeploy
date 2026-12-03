# test639 — combined resource completeness and identifier feedback

Date: 2026-12-03 UTC
Execution type: Hosted plan-only failure diagnosis plus local source regression validation; no customer workload executed
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project)
Source baseline: `178506e85eb660ab332040f0f26267968f3b5903`
Commit: `a79ea338` (current PR source commit)
AWS account: `654654474502`
AWS region: `us-east-1`

## Resources created

No customer workload resources. The v89 hosted request failed during proposal generation before CodeBuild, artifact persistence, or Terraform planning. Its uncertain provider call was explicitly abandoned through the supported reconciliation endpoint; it was not retried.

## Commands executed

- Authenticated safe run-detail request for `3a72584a-f8ea-4f66-a094-14673060b7af`; only fixed diagnostic fields and sanitized validation guidance were inspected.
- Authenticated `POST /api/v1/generated-plan-runs/3a72584a-f8ea-4f66-a094-14673060b7af/reconcile-generation` with `abandon_attempt=true`.
- `PYTHONPATH=apps/api/src .../.venv-pr399/bin/python -m pytest -q tests/test_terraform_generation.py` — 155 passed.
- `make verify VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,267 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose config passed. One existing Starlette/httpx deprecation warning.
- `GITHUB_PR_NUMBER=639 .../.venv-pr399/bin/python scripts/check_doc_conventions.py` — passed.

## Observed result

Run `3a72584a-f8ea-4f66-a094-14673060b7af` used `terraform-nova2-contract-v89`. Safe diagnostics reported `provider_unavailable`, five attempts/four retries, 52,954 input tokens, 12,456 output tokens, 116,221 ms, and unknown cost. Sanitized feedback had two missing `resources[*].rationale`, plus `string_pattern_mismatch` for `resources[*].name` and `resources[*].resource_id`. There was no proposal hash, CodeBuild, artifact, cost/policy result, or customer workload execution.

Reconciliation changed the run to terminal `FAILED` / `GENERATION_ATTEMPT_ABANDONED`. The customer revision remains submitted with `decision=null`.

## Teardown

No resources were created, so no teardown was required.

## Final boundary

This PR adds fixed combined guidance and regression coverage without weakening the strict contract. A fresh same-digest request after protected v90 release is still required. No customer approval, apply, or destroy is part of this test.

## Follow-up hosted evidence

PR #639's exact protected v90 release was applied successfully: plan `47175716144` and apply `47176837090`; six Lambda hashes matched release object version `AX5Rg0a_3NrrNclMD2OO.6B0I9fO8PCb`, migrations succeeded, and `/healthz` returned HTTP 200. The fresh same-digest revision `bac5f650-8a3c-4697-b0c9-18d99c940182` remained submitted with `decision=null`.

Its sole v90 plan-only run `5268ba5e-cdbb-42bf-a39c-4ee283cc397e` failed before proposal hash, CodeBuild, artifact, or Terraform plan. Safe diagnostics: five attempts/four retries, 65,722 input / 13,349 output tokens, 72,350 ms, estimated cost unavailable; validation feedback had missing `resources[*].rationale` and `secret_consumer_binding_not_compiled`. The feedback entry did not retain its combined guidance. Source tracing found `_ALLOWED_FEEDBACK_GUIDANCE` omitted `_COMBINED_SECRET_BINDING_AND_RATIONALE_GUIDANCE` and the v90 combined resource guidance. PR #640 adds both values and persistence regression checks. No raw model output or customer workload action occurred.
