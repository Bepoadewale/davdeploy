# ticket666

PR: https://github.com/Bepoadewale/davdeploy/pull/666
Branch: `fix/nova-v114-role-policy-binding`

## Problem / goal

The v113 hosted request failed after five attempts because its managed RDS secret binding selected a resource that was not an inline `aws_iam_role_policy`. The next repair will make that exact feedback tell Nova how to match the binding to a declared resource, and how to report the limitation if the graph contains no inline role policy.

## Current repo state

PR #665 is merged at `89caa28d539ee744a52a4351f6493181923a3a80`. The v113 hosted request is terminally failed with no artifact or plan. Full sanitized evidence is in `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`.

PR #666 merged as `f4de5d0ea5f656757f05dfee8dc6ea3c6a55a543`. The single v114 hosted request also failed before artifact or plan creation, with sanitized `duplicate_terraform_address` feedback; PR #667 tracks the next candidate.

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

Implementation and protected v114 control-plane release are complete. Final PR-head CI passed on `0953c62e2d760fd2b0229274912af475469db7a3` in run `47461358195`; merged-main CI passed in run `47462052222`. Plan `47462826134` and exact saved-plan apply `47463434488` completed with 0 additions, 8 changes, and 0 destroys; all six Lambda packages and `/healthz` were verified. The single v114 hosted request failed with `duplicate_terraform_address`; hosted acceptance remains pending under PR #667.

## Tests / validation performed

- `git diff --check` — passed before push and after the schema-size correction.
- Local test suites — intentionally not run for the active hosted acceptance goal.
- GitHub Actions run `47459764297` — six jobs passed; `python` and `local-e2e` failed on the same schema-size assertion (7,552 bytes vs. 7,500).
- GitHub Actions run `47460560893` — all eight jobs passed on implementation commit `192ef640`; Python reported 2,349 passed and one Starlette deprecation warning; dependency audit found no known vulnerabilities. Current PR-head verification is reported in the PR body.
- Final PR-head CI `47461358195` and merged-main CI `47462052222` — all eight jobs passed.
- Protected v114 plan/apply `47462826134` / `47463434488` — exact saved plan passed integrity verification; 0 added / 8 changed / 0 destroyed; migrations completed after an Aurora resume retry.
- Hosted v114 run `907bde2a-d477-4cb3-89f0-9492c31f4a39` — terminal `proposal_invalid`, five attempts/four retries, sanitized `duplicate_terraform_address`; no artifact or plan.

## Evidence files produced

- `docs/tickets/ticket666.md`
- `docs/test/test666.md`
- Private sanitized run ledger: `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`

## Boundaries

This work stops at a valid review-only plan. No customer decision, approval, workload execution, apply, or destroy is authorized by this ticket.

## Follow-up work

Do not replay v113 or v114. PR #667 strengthens the duplicate-address repair; after its CI, merge, protected release and read-only preflight, send exactly one fresh hosted v115 request.
