# ticket667

PR: https://github.com/Bepoadewale/davdeploy/pull/667
Branch: `fix/nova-v115-unique-terraform-address`

## Problem / goal

The v114 hosted Nova request failed after five attempts because two declared resources used the same `(resource_type, name)` Terraform address. Existing general prompt text asks for unique addresses, but the fixed validator feedback only restates that requirement and did not help Nova produce a corrected graph. Make the duplicate-address repair concrete while preserving the graph and stable resource IDs.

## Current repo state

PR #666 is merged at `f4de5d0ea5f656757f05dfee8dc6ea3c6a55a543`. Its v114 hosted request is terminally failed with no artifact or plan. Full sanitized evidence is in `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`.

The v115 draft implementation replaces the one-line duplicate-address repair with an explicit `_2`, `_3` naming rule and graph-preservation constraints. It keeps `resource_id` unchanged and bumps the generation contract to v113. CI found two existing tests still hardcoded to v112; those expectations are now updated to v113.

## Research / references used

- Hosted run `907bde2a-d477-4cb3-89f0-9492c31f4a39`; prompt `terraform-nova2-contract-v112`, five attempts, four retries, terminal `NOVA_GENERATION_FAILED`.
- Sanitized feedback: `duplicate_terraform_address` on the complete proposal; no raw model output or proposal hash was returned.
- The graph checklist already requires unique `(resource_type, name)` addresses. The fixed guidance in `apps/api/src/davdeploy/terraform_generation.py` needs an actionable naming repair that keeps `resource_id` and references separate.

## Work planned for the PR

- Give fixed duplicate-address feedback a concrete way to choose distinct valid snake_case names for resources of the same type.
- Preserve each stable resource ID, resource type, dependencies, typed references, requirements, and graph; never rename IDs or alter resource types to evade validation.
- Add focused regression coverage for exact fixed feedback and sanitizer output; bump the generation contract to v113.
- Record the v114 run, fixes, CI outcomes, protected release, preflight, and v115 hosted result.

## Acceptance criteria

- Duplicate Terraform addresses receive standalone actionable feedback with a concrete naming rule and graph-preservation boundary.
- Regression coverage verifies the fixed feedback is sanitized and does not expose proposal values or resource IDs.
- Final PR-head and merged-main CI pass; exact commands, outcomes, and relevant logs are reported.
- Protected control-plane plan/apply and release verification complete; post-release read-only preflight is clean.
- One fresh hosted request reaches an inspectable, costed, policy-checked review-only plan. No customer decision, approval, workload execution, apply, or destroy occurs.

## Acceptance status

Implementation, final PR-head/merged-main CI, and protected v115 control-plane release are complete. Exact-head CI `47466932648` and merged-main CI `47467678331` passed all eight jobs. The single v115 hosted request failed before artifact or plan creation with a combined secret-field/binding conflict. PR #668 tracks the next correction; hosted acceptance remains pending.

## Tests / validation performed

- Local test suites — intentionally not run for the active Nova hosted acceptance goal.
- `git diff --check` — passed after implementation and evidence edits.
- Focused test `test_duplicate_terraform_address_feedback_gives_safe_unique_name_repair` added; local test suites are intentionally not run.
- Bootstrap CI `47464962450` failed docs conventions because the initial `test667.md` lacked the required `Commit:` marker; added it in `6627b75a`.
- CI `47465249245` and `47465379730` each found two tests hardcoded to prompt v112 after the intended v113 bump: the usage-record filter raised `KeyError: model_calls`, and the safe-diagnostics comparison expected v112. Updated both tests to v113.
- Final PR-head CI `47466138307` — all eight jobs passed on exact head `fd36bd5b12f84de6828f0cba1a940a43c03f8052`; Python reported 2,350 passed and one Starlette deprecation warning; pip-audit found no known vulnerabilities, with private `davdeploy` not present on PyPI. E2E and cloud contracts passed.
- Final evidence-head CI `47466932648` and merged-main CI `47467678331` — all eight jobs passed.
- Protected v115 plan/apply `47468389054` / `47468922526` — exact saved plan integrity passed; 0 added / 8 changed / 0 destroyed; all six Lambda packages and `/healthz` verified.
- Hosted v115 run `44810fe6-ecfa-4c8f-9454-d74370329306` — terminal `proposal_invalid`, five attempts/four retries, sanitized combined Lambda/role-policy secret credential and binding-environment conflict; no artifact or plan.

## Evidence files produced

- `docs/tickets/ticket667.md`
- `docs/test/test667.md`
- Private sanitized run ledger: `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`

## Boundaries

This work stops at a valid review-only plan. No customer decision, approval, workload execution, apply, or destroy is authorized by this ticket.

## Follow-up work

Do not replay v114 or v115. PR #668 covers the next combined secret-binding failure; after its CI, merge, protected release, and read-only preflight, send exactly one fresh hosted v116 request.
