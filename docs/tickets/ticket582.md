# ticket582 — Repair API Gateway typed references from schema-valid outputs

PR: #582
Branch: `fix/nova-api-reference-feedback-582`

## Problem / goal

The deployed v40 hosted plan-only attempt failed during Nova proposal validation
with `unknown_reference_output`. Safe diagnostics identified an API-to-API
reference using `aws_arn` while the referenced API declared output categories
`aws_arn,https_url`. Current repair guidance says to use a declared output but
does not explain the common API Gateway v2 distinction between API IDs, API
URLs, and execution ARNs. Add fixed, schema-bound guidance so Nova can repair
the whole API Gateway graph without inventing output names, changing customer
requirements, weakening validation, or expanding the plan-access profile.

## Current repo state

- Main and deployed control plane are at `b93e36ecad49216ad2644ea54c090d631160d4d8` (PR #581).
- Protected apply `46235626859` succeeded; migrations passed, `/healthz` returned
  HTTP 200, and all six Lambdas match the exact release ZIP.
- Fresh same-digest revision `3f37cac0-37b3-4d5b-84f7-03a82c655e07` is submitted,
  with null decision and `UNEXECUTED_APPROVAL_ONLY`.
- Hosted v40 run `f7852fed-586c-4842-b748-b50617b59669` failed before Terraform
  planning or CodeBuild with `NOVA_GENERATION_FAILED` / `proposal_invalid` and
  sanitized issue `unknown_reference_output`; it used two attempts, 16,570 input
  and 3,593 output tokens. No artifact, plan, or workload resource was created.
- The private root checkout remains detached and has protected untracked
  `--only-show-errors`, `.venv-pr399/`, and provider lockfiles. Implementation is
  isolated in this worktree.
- Independent draft PR #519 remains untouched.

## Research / references used

- HashiCorp AWS provider documents `aws_apigatewayv2_api` attributes `id`,
  `api_endpoint`, `arn`, and `execution_arn`:
  https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/apigatewayv2_api
- The `aws_apigatewayv2_api` `id` is the API identifier. `api_endpoint` is the
  HTTP/WebSocket endpoint URL. `execution_arn` is the ARN prefix for permission
  policy use, not the API identifier:
  https://registry.terraform.io/providers/hashicorp/aws/6.37.0/docs/resources/apigatewayv2_api
- Current prompt v40 has generic `_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE` and typed
  reference examples for SQS, Lambda, and RDS, but no API Gateway-specific pair.
- Keep provider schema validation, typed references, fixed plan-access profile,
  approvals, state, and execution behavior unchanged.

## Work planned for the PR

- Add fixed guidance for API Gateway v2 resource references that distinguishes
  API identifier (`id`/`resource_name`), endpoint (`api_endpoint`/`https_url`),
  and execution ARN (`execution_arn`/`aws_arn`) use.
- Select the guidance only from sanitized API resource-category labels; do not
  expose model-generated IDs, output names, argument paths, or values.
- Bump the Nova prompt version and add regression tests for valid and invalid
  API-reference repairs, sanitization, and fail-closed behavior.
- Record one fresh same-digest hosted plan-only attempt after merge/deployment.

## Acceptance criteria

- [x] API-to-API unknown-output feedback gives precise, provider-schema-bound
  examples for API ID, endpoint URL, and execution ARN roles.
- [x] The prompt tells Nova to copy exact declared output names and types and to
  report a limitation when no schema-supported matching output exists.
- [x] Feedback exposes only fixed categories/guidance; no generated identifier,
  output name, argument path, or value appears in diagnostics.
- [x] Existing strict graph/provider validation, policy, plan-access profile,
  IAM, approval, and execution behavior are unchanged.
- [x] Focused tests, full verification, documentation checks, and
  implementation-head GitHub CI pass.
- [ ] After deployment, one fresh same-digest v41 plan-only run is recorded.
  Customer approval and apply remain separate and require the exact valid plan.

## Acceptance status

- [x] API-to-API unknown-output feedback gives fixed schema-bound guidance for
  API identifier, endpoint URL, and execution ARN use.
- [x] The repair copies exact output names/types and fails closed when the
  provider schema cannot establish a safe pair.
- [x] Feedback contains only fixed categories and guidance; generated ID and
  output-name test markers are absent from stored feedback and the repair input.
- [x] No graph validator, plan-access, IAM, policy, approval, state, or execution
  behavior changed.
- [x] Focused tests, full verification, documentation checks, and diff checks
  pass locally.
- [x] Evidence-head CI run `46259873874` passed all seven checks,
  including hosted `local-e2e`; automated review found no issues on commit
  `092c3294ee23a88f891a38122d0c3efb8d7826b8`.
- [ ] After merge/deployment, a fresh same-digest v41 plan-only outcome is
  recorded. Customer approval and apply remain separate.

## Tests / validation performed

- Read-only authenticated inspection of v40's customer-safe run diagnostics.
- v40 produced no artifact, Terraform plan, CodeBuild build, approval, or
  customer workload change.
- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_terraform_generation.py -q` — 94 passed.
- `GITHUB_PR_NUMBER=582 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,134 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed.
- `GITHUB_PR_NUMBER=582 python3 scripts/check_doc_conventions.py` and `git diff --check` — passed.
- No local Compose stack or clean-room cycle was started; GitHub-hosted `local-e2e` remains the integration gate.

Deployment and the v41 hosted plan-only outcome remain pending. A fresh CI run
is required for this final evidence update before merge.

## Evidence files produced

- `docs/test/test582.md`

## Boundaries

- Do not retry v40; use a new run after the prompt fix is deployed.
- Do not change the immutable customer source digest or remove API, private file,
  relational read/write, asynchronous processing, or health requirements.
- Do not widen the plan-access resource allowlist, permissions, IAM, or execution
  path. Do not approve or apply a customer workload in this PR.
- Do not change the control plane's infrastructure/state except through the
  existing protected exact-saved-plan release workflow after required checks.
- GitHub-hosted `local-e2e` owns integration-stack proof; do not start local
  Compose or a local clean-room cycle.
- Preserve protected root files and all unrelated worktrees.

## Follow-up work

- If v41 produces an inspectable exact plan, check required behavior, real
  regional pricing, policy, health assertions, and ownership; then ask the user
  to approve that exact plan before any customer mutation.
- If v41 fails, record its sanitized evidence and continue with the earliest
  dependency-ready correction. The full hosted application lifecycle and matrix
  certification remain unmet.
