# ticket675 — classify Lambda preflight AWS errors safely

PR: https://github.com/Bepoadewale/davdeploy/pull/675
Branch: `fix/terraform-preflight-error-classification`

## Problem / goal

The v122 protected plan's Lambda preflight reported `api_status=unavailable` for all six functions because it discarded AWS CLI errors. Terraform itself still reports `lambda:GetFunction` explicit denial even though IAM simulation allows it. Classify only fixed AWS error categories and confirm the GitHub runner's assumed role label without exposing raw diagnostics.

## Current repo state

PR #674 merged at `19881b8a55eca2f4de6c3bca87afcafc5f943663`. The protected plan `47490797618` reported all six preflight requests as unavailable, then failed during Terraform planning with `aws_explicit_access_denial`, `lambda:GetFunction`, and labels `.policy`, `.cognito_link`, and `.cognito_email_sender`. No KMS metadata was returned, so the prior key hypothesis remains unverified. No saved plan or apply occurred.

## Research / references used

- Protected plan `47490797618` safe preflight and Terraform summaries.
- Read-only IAM simulation allows `lambda:GetFunction` on the plan role.
- `scripts/summarize_lambda_kms_preflight.py` and `.github/workflows/terraform-plan.yml`.
- GitHub OIDC configuration for the protected `terraform-plan` environment.

## Work planned for the PR

- Parse only known AWS CLI error-code tokens and map them to fixed labels such as `access_denied`, `resource_not_found`, `throttled`, or `other_error`.
- Capture CLI stderr in an ephemeral file with an exit cleanup trap and never print it.
- Safely classify the caller ARN as `expected_plan_role` or `unexpected_role` without printing the ARN.
- Keep preflight calls non-blocking and keep IAM permissions unchanged.
- Add tests for known/unknown error categories, caller role labels, and raw-text suppression.
- Run GitHub CI only; no local test suites for this Nova goal.

## Acceptance criteria

- [x] AWS CLI `AccessDeniedException` is distinguished from not-found and other safe categories.
- [x] Logs identify expected/unexpected plan role using a fixed label only.
- [x] Raw stderr, caller ARN, code URL, key ARN, environment variables, and customer payload remain suppressed.
- [x] Preflight remains non-blocking and does not change IAM permissions.
- [ ] PR-head and merged-main CI pass and exact runs are recorded.
- [ ] One protected plan provides enough evidence to resolve the Lambda denial; no customer action or apply.

## Acceptance status

Implementation now captures AWS CLI errors in a temporary file with EXIT cleanup, maps only known error codes to fixed labels, and emits the expected/unexpected plan-role label without outputting the caller ARN. All Lambda queries remain fixed, non-blocking, and permission-neutral. Regression tests cover error categories and role labels. Corrected implementation head `9b6241719d66336da094f4e3f402b0d0f1751911` passed all eight GitHub checks in run `47491528891`; final evidence head `c86da4c536e003f12663cb78d002cddb003a04cd` also passed all eight in run `47492150593`. Python reported Ruff passed and 2,364 tests passed with one existing Starlette deprecation warning; `pip-audit` found no known vulnerabilities (private `davdeploy` is unavailable on PyPI). Merge and the next protected plan remain pending.

## Tests / validation performed

- No local test suites run.
- `git diff --check`: passed.
- Local test suites: not run, per owner preference for the active Nova hosted acceptance goal.
- GitHub Actions run `47491528891` passed all eight jobs. Python ran `make lint && make test && .venv/bin/pip-audit`: Ruff passed, 2,364 tests passed with one Starlette deprecation warning, no known vulnerabilities; the private `davdeploy` package is not on PyPI. Cloud-contracts and GitHub-hosted integration passed.

## Evidence files produced

- `docs/tickets/ticket675.md`
- `docs/test/test675.md`
- Private ledger: `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`

## Boundaries

This is a read-only diagnostic for DavDeploy's control-plane deployment role. No permission changes, customer workload actions, approvals, apply, or destroy are included.

## Follow-up work

Use the fixed output to determine whether the role configuration or Lambda resource access is wrong. Do not add broad permissions or run a customer workload until the failure mechanism is established.
