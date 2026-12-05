# ticket666

PR: https://github.com/Bepoadewale/davdeploy/pull/666
Branch: `fix/nova-v114-role-policy-binding`

## Problem / goal

The v113 hosted request failed after five attempts because its managed RDS secret binding selected a resource that was not an inline `aws_iam_role_policy`. The next repair will make that exact feedback tell Nova how to match the binding to a declared resource, and how to report the limitation if the graph contains no inline role policy.

## Current repo state

PR #665 is merged at `89caa28d539ee744a52a4351f6493181923a3a80`. The v113 hosted request is terminally failed with no artifact or plan. Full sanitized evidence is in `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`.

## Research / references used

- Hosted run `07927d76-f055-4929-b314-fd529563460e`; prompt v111, five attempts, four retries, terminal `NOVA_GENERATION_FAILED`.
- Sanitized feedback: `secret_consumer_binding_not_compiled` on `managed_rds_secret_consumers`, category `role_policy_resource_type_mismatch`.
- Existing typed binding compiler and role-policy schema in `apps/api/src/davdeploy/terraform_generation.py`.

## Work planned for the PR

- Add standalone fixed repair guidance for `role_policy_resource_type_mismatch`.
- Instruct Nova to inspect the complete resource list and select the ID whose declared type is exactly `aws_iam_role_policy`.
- Forbid selecting managed policies/attachments or changing the graph; report a limitation when no existing inline policy is present.
- Clarify the structured schema field and bump the prompt contract to v112.
- Add exact sanitizer and schema regression coverage.

## Acceptance criteria

- The standalone role-policy mismatch receives the new fixed guidance; combined multi-resource type mismatches retain their existing guidance.
- Schema names the exact matching resource type, with no resource IDs or values exposed in feedback.
- Final PR-head CI passes; command outcomes and relevant logs are recorded in the PR verification report.
- Protected control-plane release and read-only preflight complete before exactly one hosted request.
- Hosted acceptance reaches an inspectable, costed, policy-checked review-only plan, with no customer decision, approval, workload execution, apply, or destroy.

## Acceptance status

Implementation is complete. All eight GitHub CI checks passed on implementation commit `192ef640bbfd18a755b69adbefdf0e00c657fc1a` in run `47460560893`. Initial CI exposed and helped correct a schema-size overage; current PR-head verification is tracked in the PR report. Hosted acceptance is pending.

## Tests / validation performed

- `git diff --check` — passed before push and after the schema-size correction.
- Local test suites — intentionally not run for the active hosted acceptance goal.
- GitHub Actions run `47459764297` — six jobs passed; `python` and `local-e2e` failed on the same schema-size assertion (7,552 bytes vs. 7,500).
- GitHub Actions run `47460560893` — all eight jobs passed on implementation commit `192ef640`; Python reported 2,349 passed and one Starlette deprecation warning; dependency audit found no known vulnerabilities. Current PR-head verification is reported in the PR body.

## Evidence files produced

- `docs/tickets/ticket666.md`
- `docs/test/test666.md`
- Private sanitized run ledger: `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`

## Boundaries

This work stops at a valid review-only plan. No customer decision, approval, workload execution, apply, or destroy is authorized by this ticket.

## Follow-up work

After final CI, merge the correction, release through the protected control-plane workflow, repeat read-only preflight, then send exactly one fresh hosted request. Never replay a terminally failed run.
