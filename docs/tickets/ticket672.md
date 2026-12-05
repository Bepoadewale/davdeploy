# ticket672 — expose allowlisted Lambda read actions in plan failures

PR: https://github.com/Bepoadewale/davdeploy/pull/672
Branch: `fix/terraform-lambda-safe-diagnostics`

## Problem / goal

The v119 protected plan summary identified `aws_lambda_function` and an explicit AWS denial, but did not report an action because Lambda API names were missing from the safe action allowlist. Add fixed labels for the Lambda read actions used by this control-plane root so the next plan can expose the safe operation name without raw diagnostics or values.

## Current repo state

PR #671 merged as `006ac461d2185935bc62eb9e1e4d5e8664331917`; its final-head CI passed, and merged-main CI is pending. Protected plan `47481480065` failed during Terraform planning and safely reported `aws_explicit_access_denial; terraform_resource_types=aws_lambda_function`. No `aws_actions` field was emitted. CloudTrail showed no failed authorization call in the matching interval. IAM simulation for `davdeploy-terraform-plan-github` allowed `lambda:GetFunction`, `GetFunctionConfiguration`, `GetPolicy`, `ListTags`, and `GetFunctionEventInvokeConfig` with no missing context. No apply ran or saved plan was published.

## Research / references used

- `scripts/summarize_terraform_failure.py` fixed AWS service/action allowlist.
- Terraform Lambda resource declarations in `infrastructure/terraform/serverless-control-plane`.
- Protected plan run `47481480065`, CloudTrail event review, and read-only IAM simulation.

## Work planned for the PR

- Add the Lambda read actions used by the control-plane resource types to the fixed service/action allowlist.
- Do not change IAM policy, Terraform resources, or AWS permissions.
- Add regression tests for recognized Lambda actions and unknown action rejection.
- Run required GitHub CI only; no local test suites and no customer hosted request.
- After merge, run one protected plan on the exact main SHA and inspect its safe output.

## Acceptance criteria

- [x] Expected Lambda read actions are emitted as fixed allowlisted labels.
- [x] Unknown action text and all raw values remain suppressed.
- [x] Regression tests cover allowlisted and unknown Lambda actions.
- [ ] PR-head and merged-main CI pass; exact commands and run IDs are recorded. PR-head run `47482246597` passed all eight jobs; merged-main CI remains pending.
- [ ] A new protected plan yields an actionable safe action or succeeds; no apply without successful reviewed plan.

## Acceptance status

The v119 failure is narrowed to an `aws_lambda_function` resource type. IAM simulation allows the common read actions. The allowlist now includes the five simulated Lambda read-action labels and regression coverage for known and unknown operations. PR-head CI `47482246597` passed; merged-main CI and another protected plan remain pending. No local suite or customer workload request has run for this PR.

## Tests / validation performed

- Local test suites: intentionally not run for the active Nova hosted acceptance goal.
- `git diff --check`: passed after implementation.
- GitHub Actions CI: implementation head `47482246597` passed all eight jobs; `make lint && make test && .venv/bin/pip-audit` reported 2,355 passed and no known vulnerabilities. The private `davdeploy` package could not be audited because it is not on PyPI. Merged-main CI is pending.

## Evidence files produced

- `docs/tickets/ticket672.md`
- `docs/test/test672.md`
- Private incident and goal ledger: `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`

## Boundaries

No customer hosted request, decision, approval, workload execution, Terraform apply, or destroy is part of this diagnostic change. It changes only the allowlisted log vocabulary.

## Follow-up work

After CI and merge, run one protected plan on the exact merged SHA. Review its safe action and resource-type details; proceed to exact saved-plan apply only when a successful plan's scope has been reviewed.
