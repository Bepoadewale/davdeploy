# ticket624

PR: #624 — allow one final bounded Nova proposal repair  
Branch: `fix/nova-final-shape-repair-624`

## Problem / goal

The first unmet hosted gate remains a valid, costed, policy-checked saved plan. The post-v77 hosted request used all three semantic attempts but failed validation on its last attempt with two safe counters. Allow one final complete-proposal repair inside the unchanged total generation deadline, and add tests proving four-attempt recovery remains strictly bounded. Preserve all typed validation, policy, approval, and execution boundaries.

## Current repo state

- Backend main `6acfc282a4680338ba07f183f7c635791a772f99` is deployed and healthy; the exact versioned release package, six Lambda hashes, and Nova runner read scope match.
- Hosted run `3f330fdf-5bd5-41cf-9535-783ebb73d775`, prompt `terraform-nova2-contract-v77`, failed before artifact creation after 3 attempts/2 repairs. Safe diagnostics: 38,064 input / 7,210 output tokens, 40,713 ms, cost unavailable, failure `proposal_invalid`; final feedback counts were one `value_error` at `resources[*]` and one `extra_forbidden` at `proposal`.
- Revision `d2a82d19-af5f-474b-8553-4aabd948855c` remains submitted, decision null, and `UNEXECUTED_APPROVAL_ONLY`. No artifact, CodeBuild/Terraform plan, customer approval, apply, or destroy resulted.
- The v77 attempt reduced the final diagnostic set, but the required saved-plan gate remains unmet. Raw model output and plan/state bytes were not accessed.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py`: configurable 1–3 semantic attempt cap and unchanged total generation deadline.
- `apps/api/src/davdeploy/service.py`: hosted product generator configuration.
- `tests/test_terraform_generation.py` and `tests/test_customer_plan_review.py`: bounded retry and product-service defaults.
- `docs/test/test623.md`: safe evidence for the v77 terminal failure.

## Work planned for the PR

- [x] Allow up to four semantic attempts while keeping the existing 120-second total generation deadline.
- [x] Configure the hosted product service for four attempts and bump the prompt version to v78.
- [x] Add a regression proving an invalid first three outputs can recover on the fourth, with safe feedback and unchanged trusted context.
- [x] Add regressions proving the configured attempt cap and total deadline remain fail-closed.
- [x] Run focused/full validation, documentation conventions, and diff checks; CI `46644659822` passed all seven jobs on implementation head `f57dce664ec76b5560c986b0a7851addd9a03a72`.
- [ ] After merge and exact-SHA deployment, make exactly one fresh same-digest v78 plan-only attempt and record only safe status and allowlisted artifact metadata.

## Acceptance criteria

- [x] Four semantic attempts can recover a proposal rejected on the first three, without relaxing schema validation or changing trusted context or approval gates.
- [x] No more than four attempts occur; the existing total deadline still bounds the run.
- [ ] The hosted attempt produces a valid saved plan with policy and cost evidence or a safe terminal failure without customer approval or execution.
- [x] Focused tests, full verification, documentation conventions, and diff checks pass; final-head CI remains pending.

## Acceptance status

Draft PR opened from a bootstrap commit. The v77 failure is recorded in `docs/test/test623.md`. Implementation, focused/full validation, docs conventions, and diff checks are complete. CI `46644659822` passed all seven jobs on implementation head `f57dce664ec76b5560c986b0a7851addd9a03a72`; this ticket update needs final-head CI. Merge, deployment, and v78 hosted acceptance remain pending.

## Tests / validation performed

- Focused suite: `/Users/adewale/Projects/davdeploy/.venv/bin/pytest -q tests/test_terraform_generation.py tests/test_queue_and_model_gateway.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py` — 243 passed.
- Full verification: `make VENV=/Users/adewale/Projects/davdeploy/.venv verify` — 2,240 tests passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose configuration passed.
- `python3 scripts/check_doc_conventions.py` and `git diff --check` passed.
- Required GitHub CI run `46644659822` passed all seven jobs for implementation head `f57dce664ec76b5560c986b0a7851addd9a03a72`.

## Evidence files produced

- This PR ticket.
- `docs/test/test623.md` records the v77 result.
- `docs/test/test624.md` will record the post-deploy v78 plan-only run.

## Boundaries

Keep strict envelope parsing, typed validation, normalizers, policy, and customer approval/execution controls unchanged and fail-closed. Do not access raw model output, raw Terraform plan/state, secrets, or signed URLs. Do not approve or execute the customer workload. Do not call Nova until this focused PR is merged and its exact main SHA is deployed.

## Follow-up work

If the v78 run remains invalid, use only the next sanitized diagnostics to select the next fix. Continue until a valid saved plan passes the cost and policy gates; customer approval and apply remain separate.
