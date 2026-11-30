# test595 — Exact API Gateway reference diagnostics

Date: 2026-11-30

Execution type: Hosted Nova plan-only validation followed by local regression
tests. The hosted request could not reach Terraform planning.

Customer repository: Synthetic Nova validation workspace; source contents were
not retrieved.

Commit: Hosted baseline `dac610c1506ea8cb2863299711b1c14e74cc3150`; PR
implementation commit pending.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

None. Hosted v52 run `3551d0c2-786a-44d8-99f8-83e06e5a4265` failed during
proposal validation before CodeBuild or Terraform. The run was unapproved and
plan-only; it produced no plan artifact or workload resources.

## Commands executed

- Authenticated workspace-admin CLI reads checked the source revision, prior
  revision digest, project run history, and latest run diagnostics. No tokens,
  proposal values, or raw plan/state were printed.
- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_terraform_generation.py tests/test_nova_api_gateway_id_normalization.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py -q`
  — 198 passed, one existing Starlette deprecation warning. An initial run
  exposed a missing sanitizer allowlist update; it was fixed before this pass.
- `GITHUB_PR_NUMBER=595 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`
  — 2,171 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose
  syntax passed. No local Compose services were started.
- `GITHUB_PR_NUMBER=595 python3 scripts/check_doc_conventions.py` and
  `git diff --check` — passed.

## Observed result

The hosted v52 run failed before CodeBuild/Terraform with
`NOVA_GENERATION_FAILED` / `proposal_invalid`, prompt v52, two attempts,
18,565 input tokens, 2,962 output tokens, and unavailable cost. Safe feedback
identified `unknown_reference_output`, target/consumer categories `api`, and
reference type `resource_name`, but did not identify exact resource types. No
artifact, plan, approval, apply, destroy, or customer workload was produced.

## Teardown

None required; no workload resources were created.

## Final boundary

This plan-only result does not prove a valid costed plan, customer approval,
deployment, lifecycle behavior, GPU readiness, or certification. This PR does
not approve or apply a customer plan.
