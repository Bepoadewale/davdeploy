# ticket664

PR: https://github.com/Bepoadewale/davdeploy/pull/664
Branch: `fix/nova-v112-secret-binding-conflict`

## Problem / goal

The single v111 hosted Nova generation request failed after five attempts. Sanitized feedback reported a model-authored secret-like value in an `aws_lambda_function` resource argument and a conflict between the managed RDS secret binding and the same Lambda environment variable. The next prompt must explain one safe, complete repair for both findings while preserving the existing resource graph.

## Current repo state

PR #663 is merged at `9841e8bcfceae6a5ff63631624dbb30ed1ec4de5`. Its v111 prompt fixes the earlier secret-reference location and inline policy binding issues. The v111 hosted failure and sanitized evidence are in the private goal ledger at `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`.

## Research / references used

- Hosted v111 generation run `532190f6-1597-4996-b483-77a8fe89491d`; terminal `NOVA_GENERATION_FAILED`, five attempts, no artifact or plan.
- Sanitized feedback: `credential_value` / `secret_field` / `resource_argument` on `aws_lambda_function`; `secret_consumer_binding_not_compiled` with `lambda_bound_environment_variable_conflict`.
- Existing compiler contract for `managed_rds_secret_consumers` and shared repair guidance in `apps/api/src/davdeploy/terraform_generation.py`.

## Work planned for the PR

- Add combined guidance for the exact paired secret-value and bound-environment conflict.
- Clarify the structured output schema so the selected `_SECRET_ARN` key is omitted from Lambda arguments.
- Bump the prompt contract to v110 and update runtime expectations.
- Add a focused regression and schema assertion.

## Acceptance criteria

- Both feedback records receive the same combined, graph-preserving guidance.
- Guidance forbids copying or transforming secret-like values and tells the model to omit only the binding-selected environment key while preserving unrelated variables.
- No resource graph expansion or customer behavior weakening is suggested.
- Required CI checks pass for the final PR head.
- Protected control-plane release and preflight complete before one new hosted request.
- Hosted acceptance reaches an inspectable, costed, policy-checked review-only plan; no customer decision, approval, apply, or destroy occurs.

## Acceptance status

Implementation is complete. All eight GitHub CI checks passed on implementation commit `0e853157257c68b7f9742f1f70ca2de97782db12` in run `47446125161`. CI for the final evidence update is pending. Hosted acceptance is pending and will be recorded only after the protected release and the next single hosted run.

## Tests / validation performed

- `git diff --check` — pending.
- GitHub PR checks — pending; local test suites are intentionally not run for the active hosted acceptance goal.

## Evidence files produced

- `docs/tickets/ticket664.md`
- `docs/test/test664.md`
- Private sanitized run ledger: `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`

## Boundaries

This work stops at a valid review-only plan. No customer decision, approval, customer workload execution, apply, or destroy is authorized by this ticket.

## Follow-up work

After CI and protected release, run read-only Bedrock/IAM/configuration preflight, then issue exactly one hosted request. Record the result and preserve terminal failure evidence without replaying a failed request.
