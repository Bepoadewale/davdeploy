# ticket628

PR: #628 — classify residual Nova proposal wrapper shapes
Branch: `fix/nova-envelope-inner-shape-628`

## Problem / goal

The deployed v81 plan-only run failed before artifact creation after 5 attempts / 4 repairs with one sanitized `extra_forbidden` at `proposal`. The fixed `proposal_wrapper_depth_exceeded` and `proposal_wrapper_sibling_mismatch` categories were absent. Raw Nova output remains uninspected, so this evidence does not prove a specific nesting depth or sibling layout. Make a residual root `proposal` object with no recognized typed proposal fields produce a fixed, value-free `proposal_wrapper_inner_shape_unrecognized` category when it is structurally an envelope; preserve ordinary resource-shape feedback when the surrounding root already contains typed proposal fields. Keep strict typed validation and all policy, approval, and execution gates unchanged.

## Current repo state

- PR #627 is merged and deployed as `b2231f0a904e1842d0d0846fbae2b46006b1de02`.
- Hosted run `9421b2a4-5d32-4946-98b9-9a1c8c5f4bbc` failed before artifact creation under prompt v81. It used 5 attempts / 4 repairs, 65,507 input / 14,160 output tokens, and 72,840 ms; estimated cost was unavailable.
- Safe final feedback contained one `extra_forbidden` at `proposal`, without either known wrapper issue. No artifact, CodeBuild dispatch, Terraform plan, pricing, or plan-level policy evidence was created.
- Revision `1153017f-c4c8-4ff3-9d83-f4dc94b3e890` remains submitted, decision null, same digest, `UNEXECUTED_APPROVAL_ONLY`; the source plan remains `APPROVAL_REQUIRED`.
- Raw model output, raw Terraform plan/state, secrets, and signed URLs were not accessed.

## Research / references used

- `docs/test/test627.md`: safe v81 terminal failure.
- `docs/tickets/ticket627.md`: bounded envelope depth and mismatch behavior from the prior release.
- `apps/api/src/davdeploy/terraform_generation.py`: proposal envelope normalization and sanitized validation feedback.

## Work planned for the PR

- [x] Add fixed safe category `proposal_wrapper_inner_shape_unrecognized` and actionable value-free repair guidance.
- [x] Keep exact-duplicate sibling checks, five-wrapper cap, strict typed proposal contract, five attempts, and 120-second total deadline.
- [x] Preserve detailed typed/resource feedback when an invalid `proposal` child is merely an extra field on an otherwise proposal-shaped root.
- [x] Add direct and generator repair tests for a residual multi-wrapper shape beyond the cap; ensure trusted context is unchanged and private marker values do not escape.
- [x] Record v81 evidence in `docs/test/test627.md` and update ticket #627.
- [x] Bump prompt identity to v82 without changing attempt or total-time limits.
- [x] Run focused/full verification, docs conventions, and diff checks; all seven final-head CI checks pass.
- [ ] After merge and exact-SHA deployment, issue exactly one fresh same-digest v82 plan-only request and record safe evidence.

## Acceptance criteria

- [ ] An unrecognized residual wrapper gets a fixed safe diagnostic and a repairable instruction without exposing raw keys/values.
- [ ] A typed proposal containing an unrelated extra `proposal` field retains its normal field-level/resource-shape feedback.
- [ ] No untrusted payload is accepted; only valid strict typed proposal output can continue.
- [x] Focused/full verification, documentation conventions, diff checks, and final-head CI pass.
- [ ] The post-deploy v82 request yields a valid saved-plan artifact with cost/policy evidence or a safe terminal failure without customer approval or execution.

## Acceptance status

Draft PR #628 is open at ticket head `30bb11f161b9512653ffdf6e3a559d591fd250e2`. Focused verification passes 250 tests; full verification passes 2,247 tests; Ruff, Actions configuration, OpenAPI, Compose, docs conventions, and diff checks pass. All seven final-head CI checks passed in run `46677553816`. Merge/deployment and hosted v82 result remain pending.

## Tests / validation performed

- Focused: `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv/bin/pytest -q tests/test_terraform_generation.py tests/test_queue_and_model_gateway.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py` — 250 passed.
- Full `make VENV=/Users/adewale/Projects/davdeploy/.venv verify` — 2,247 passed; Ruff, Actions configuration, OpenAPI, and Compose checks passed (one existing Starlette/httpx deprecation warning).
- `docs/test/test627.md` records the v81 terminal failure.
- `python3 scripts/check_doc_conventions.py` and `git diff --check` — passed.
- All seven required final-head CI checks passed in run `46676575640` for head `d55e67ba9d9e48fdfc4d578d3ac3f614fa73c8c4`; the ticket update will trigger the required final rerun.
- All seven required final-head CI checks passed in run `46677553816` for ticket head `30bb11f161b9512653ffdf6e3a559d591fd250e2`.

## Evidence files produced

- `docs/test/test627.md` records the post-deploy v81 result.
- `docs/test/test628.md` will record the post-deploy v82 request.

## Boundaries

Do not access raw Nova output, raw Terraform plan/state, secrets, or signed URLs. Do not approve or execute the customer workload. Do not issue a v82 request until #628 is merged and its exact main SHA is deployed.

## Follow-up work

Use only safe run diagnostics and artifact metadata to select a later repair. The first hosted acceptance gate remains a valid, costed, policy-checked saved plan.
