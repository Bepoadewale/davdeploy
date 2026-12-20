# ticket626

PR: #626 — improve bounded Nova resource shape repair
Branch: `fix/nova-resource-shape-guidance-626`

## Problem / goal

The first hosted acceptance gate remains a valid, costed, policy-checked saved plan. Deployed prompt v79 used all five bounded attempts and still returned a malformed resource shape plus a root-level `proposal` wrapper diagnostic. Add fixed, field-specific feedback for missing required resource properties and make combined envelope/resource-shape repair explicit. Keep the five-attempt cap, 120-second deadline, typed validation, policy, approval, and execution gates unchanged.

## Current repo state

- PR #625 (`cec11d341ffeb74d82ef8f82c945307f37be4161`) is merged and deployed; `/healthz` is healthy and the exact release package matches all six control-plane Lambda hashes.
- Hosted v79 run `79ef72cf-0767-4d19-832e-855b7ed8ec74` failed before artifact creation with `NOVA_GENERATION_FAILED` / `proposal_invalid` after 5 attempts / 4 repairs; 63,855 input / 14,746 output tokens; 106,099 ms; estimated cost unavailable.
- Final sanitized feedback counts: one `value_error` at `resources[*]`; two each of `missing` at `resources[*].rationale`, `.resource_id`, `.resource_type`, `.name`, and `.arguments`; one `extra_forbidden` at `proposal`.
- Revision `cd9204ae-9b53-46e4-a2e8-399491d27009` remains submitted, decision null, exact same source digest, and `UNEXECUTED_APPROVAL_ONLY`. No artifact, CodeBuild build, Terraform plan, customer approval, apply, or destroy occurred.
- Raw Nova output, plan/state bytes, secrets, and signed URLs were not accessed.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py`: strict response unwrapping, feedback sanitization, resource-shape guidance, and bounded retries.
- `apps/api/src/davdeploy/generated_deployment_contract.py`: required resource fields and validation contract.
- `tests/test_terraform_generation.py`: sanitized missing-field feedback and repair regressions.
- `docs/test/test625.md`: v79 hosted failure evidence.

## Work planned for the PR

- [x] Add fixed guidance for each missing required resource field without echoing model values.
- [x] Add a combined wrapper/resource-shape repair regression proving every reported issue is repaired in one complete response with trusted context unchanged.
- [x] Keep strict validation, resource schema, attempt cap, timeout, policy, and approval/execution behavior unchanged.
- [x] Update v79 evidence and ticket #625 with the verified safe failure.
- [x] Run focused/full verification, documentation conventions, and diff checks.
- [x] After merge and exact-SHA deployment, issue exactly one fresh same-digest v80 plan-only request and record its safe terminal evidence in `docs/test/test626.md`.

## Acceptance criteria

- [x] Missing `resource_id`, `resource_type`, `name`, `arguments`, and `rationale` each receive field-specific, value-free repair guidance.
- [x] When wrapper and resource-shape issues appear together, the repair request retains trusted context and requires one complete typed proposal that fixes all reported issues.
- [x] Existing strict parsing and validation reject malformed, unknown, or unsafe fields; no approval or execution gate changes.
- [x] Focused/full verification (2,243 tests), Ruff, documentation conventions, and diff checks pass; required CI checks are tracked on PR #626.
- [x] The v80 plan-only request ended in a safe terminal failure without customer approval or execution; the valid saved-plan gate remains unmet.

## Acceptance status

PR #626 merged as `e96503679d42fc60197406b6ddd8d0be1d66e142` after exact-head CI and deployed through protected plan `46662635156` / apply `46663767528`. The v80 request failed safely as recorded in `docs/test/test626.md`; the valid costed/policy-checked saved-plan gate remains unmet. PR #627 addresses the remaining proposal-wrapper failure. No customer approval or execution occurred.

## Tests / validation performed

- Focused suite: `/Users/adewale/Projects/davdeploy/.venv/bin/pytest -q tests/test_terraform_generation.py tests/test_queue_and_model_gateway.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py` — 246 passed.
- Full verification: `make VENV=/Users/adewale/Projects/davdeploy/.venv verify` — 2,243 tests passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose configuration passed.
- `python3 scripts/check_doc_conventions.py` and `git diff --check` passed.
- `docs/test/test625.md` records the v79 hosted failure.

## Evidence files produced

- `docs/test/test625.md` records the v79 safe terminal failure.
- `docs/test/test626.md` records the v80 post-deploy plan-only request.

## Boundaries

Do not access raw model output, raw Terraform plan/state, secrets, or signed URLs. Do not approve or execute the customer workload. Do not make another Nova request until PR #626 is merged and its exact main SHA is deployed.

## Follow-up work

The v79 and v80 failures are documented with safe diagnostic counters only. PR #626's field-specific guidance removed the v80 missing-resource errors; the remaining safe error is `extra_forbidden` at `proposal`. PR #627 adds bounded exact-duplicate envelope handling and safe structural classification; customer approval and apply remain separate gates.
