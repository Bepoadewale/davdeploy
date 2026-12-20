# ticket673 — expose allowlisted Terraform Lambda resource labels

PR: https://github.com/Bepoadewale/davdeploy/pull/673
Branch: `fix/terraform-lambda-resource-labels`

## Problem / goal

Identify which declared Lambda resource triggered the latest protected plan's denied `lambda:GetFunction` read, without exposing raw AWS/Terraform diagnostics, resource values, account identifiers, or customer data.

## Current repo state

PR #672 merged at `1231cd36d323225fb55edce8b7f970c74e028c8a`. Merged-main CI passed all eight checks. Protected plan `47484070419` failed during planning and safely reported `aws_explicit_access_denial`, `lambda:GetFunction`, and `aws_lambda_function`. The plan role's IAM simulation allows `lambda:GetFunction`; CloudTrail had no Lambda event in the exact plan interval, while only expected absent S3 configuration reads were logged. No saved Terraform plan was published and no apply ran.

## Research / references used

- Protected plan run `47484070419` and its safe summary.
- Read-only CloudTrail event history for `2026-12-05T05:29:30Z`–`05:30:25Z`.
- Read-only `iam:SimulatePrincipalPolicy` result for `davdeploy-terraform-plan-github`.
- `scripts/summarize_terraform_failure.py` and statically declared Lambda resource labels in `infrastructure/terraform/serverless-control-plane/main.tf`.

## Work planned for the PR

- Add a fixed allowlist for Terraform Lambda resource addresses declared by this root.
- Emit only an allowlisted resource address when it appears in a failed diagnostic.
- Add regression coverage for allowed labels, unknown labels, and suppression of raw addresses and values.
- Do not change IAM permissions, Terraform resources, or plan/apply behavior.
- Use GitHub CI only for validation during this Nova hosted acceptance goal; no local test suites.

## Acceptance criteria

- [x] Safe summary emits a declared Lambda label such as `aws_lambda_function.api` only from a fixed allowlist.
- [x] Unknown resource labels, raw diagnostic text, ARNs, values, and customer payloads remain suppressed.
- [x] Tests cover recognized and unknown resource addresses.
- [ ] PR-head and merged-main GitHub checks pass; exact commands and run IDs are recorded.
- [ ] One fresh protected plan on the exact merged SHA either succeeds with an inspectable summary or provides a more specific safe diagnosis.
- [ ] No apply, customer approval, workload execution, or destroy occurs.

## Acceptance status

Implementation and required documentation headings are present on head `7101cf38d36a5977b0caf00a94eec1870219ff82b`. Corrected-head GitHub Actions run `47485470462` passed all eight checks. Its Python job passed 2,357 tests with one existing Starlette deprecation warning; Ruff passed and `pip-audit` found no known vulnerabilities (the private `davdeploy` package is not on PyPI). The earlier run `47484908142` failed only `docs-conventions` due the ticket heading mismatch; that is corrected. PR review/merge, merged-main CI, and the next protected plan remain pending. No local test suite ran.

## Tests / validation performed

- `git diff --check`: passed for implementation and documentation changes.
- Local test suites: not run, per owner preference for the active Nova hosted acceptance goal.
- GitHub CI: `gh pr checks 673 --watch --interval 120`; run `47485470462` passed all eight jobs on head `7101cf38d36a5977b0caf00a94eec1870219ff82b`. Python ran `make lint && make test && .venv/bin/pip-audit`: Ruff passed; 2,357 tests passed with one Starlette deprecation warning; no known vulnerabilities; private `davdeploy` unavailable on PyPI for audit. Cloud contracts ran Terraform validation/TFLint and Kubernetes rendering; hosted integration passed.

## Evidence files produced

- `docs/tickets/ticket673.md`
- `docs/test/test673.md`
- Private ledger: `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`

## Boundaries

This PR changes only a fixed diagnostic vocabulary and regression tests. The next protected plan is read-only with respect to customer workloads. Any future apply remains gated on a successful plan and review of its exact scope.

## Follow-up work

Correct the required documentation headings, pass exact PR-head and merged-main CI, then run one protected plan on the exact merged SHA. Review the safe action and resource-address details. Do not apply any plan unless it succeeds and its exact scope is reviewed.
