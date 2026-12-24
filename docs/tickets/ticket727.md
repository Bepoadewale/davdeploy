# ticket727 — name the failed Nova plan pipeline step in runner logs

PR: https://github.com/Bepoadewale/davdeploy/pull/727
Branch: `fix/nova-plan-runner-failure-detail`

## Problem / goal

After #726, hosted build `davdeploy-nova-plan-only:c1540d7a…` still failed with `TERRAFORM_PLAN_REJECTED`. Yet the same staged input planned successfully in a local reproduction on the deployed code. The difference is environmental: the customer plan-only role, real remote state, Linux.

The runner logs only the coarse code. About 30 fixed failure messages in `generated_terraform_plan` map to that one code, so the failing step can't be identified without access to the customer role. Only the control plane's API role can assume it.

## Current repo state

- `main` at `5dac71f`.

## Research / references used

- Every `TerraformPlanExecutionError` message is a literal string. Two interpolate only the Terraform subcommand and exit code.

## Work planned for the PR

- `_safe_plan_pipeline_detail`: when the runner's failure wraps a `TerraformPlanExecutionError` (kept as `__context__`), print its fixed message if it matches a strict character allowlist, and the cause's class name. Any other text prints as `unclassified`.
- Cause messages are not printed: they can contain proposal-derived names.

## Acceptance criteria

- [x] The pipeline step and cause class are printed, and proposal-derived detail is not (new test).
- [x] Unexpected text prints as `unclassified` (new test).
- [x] Existing logging tests are unchanged.
- [ ] PR-head CI passes.

## Acceptance status

- Met: verified locally. Pending: CI.

## Tests / validation performed

- `pytest -q` — full suite passed. `make lint` and `pyright` — passed.

## Evidence files produced

- `docs/tickets/ticket727.md`

## Boundaries

No request data, credentials or Terraform output is printed.

## Follow-up work

- Rerun the hosted fitness-backend plan and fix the named step.
