# ticket627

PR: #627 — handle bounded nested Nova proposal envelopes
Branch: `fix/nova-bounded-envelope-depth-627`

## Problem / goal

The first hosted acceptance gate remains a valid, costed, policy-checked saved plan. Deployed prompt v80 used all five attempts and ended with one sanitized `extra_forbidden` error at `proposal`. This proves an envelope property remained after normalization, but the safe evidence cannot distinguish excessive nesting from mismatched sibling fields; raw model output stays uninspected. Permit a modestly deeper bounded envelope only when each wrapper has no siblings or its siblings exactly duplicate fields and values in the inner proposal. Add safe structural classification for any remaining wrapper error. Keep the proposal schema, typed validation, five-attempt cap, 120-second deadline, policy, approval, and execution gates unchanged.

## Current repo state

- PR #626 (`e96503679d42fc60197406b6ddd8d0be1d66e142`) is merged and deployed; `/healthz` returned healthy after one bounded timeout, and all six Lambda package hashes match the exact KMS-encrypted release object.
- Hosted v80 run `d8c1107b-8eb7-48e7-a87d-5978f9426e3b` failed before artifact creation after 5 attempts / 4 repairs; 64,129 input / 14,370 output tokens; 88,860 ms; estimated cost unavailable.
- Final sanitized feedback contained one `extra_forbidden` at `proposal`. No artifact, CodeBuild build, Terraform plan, customer approval, apply, or destroy occurred.
- Revision `e0c8328d-9ce9-4095-8fff-b4ce5c3cbef8` remains submitted, decision null, same digest, and `UNEXECUTED_APPROVAL_ONLY`.
- Raw Nova output, plan/state bytes, secrets, and signed URLs were not accessed.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py`: bounded envelope normalization, sanitized validation feedback, and strict typed parsing.
- `tests/test_terraform_generation.py`: exact duplicate, mismatched sibling, excessive depth, and bounded repair behavior.
- `docs/test/test626.md`: v80 hosted failure evidence.

## Work planned for the PR

- [x] Raise the exact-duplicate proposal-envelope limit from three to five wrappers; continue to reject mismatched siblings and wrappers beyond the limit.
- [x] Classify a remaining `proposal` wrapper as fixed `depth_exceeded` or `sibling_mismatch`, without exposing keys or values; leave unrelated typed-field errors available when the object is not a recognizable proposal envelope.
- [x] Bump prompt identity to v81 while keeping five attempts and the 120-second deadline.
- [x] Add regression tests for accepted depth, rejected excessive depth, exact duplicate preservation, mismatch rejection, and safe classification/repair.
- [x] Update v80 evidence and ticket #626.
- [x] Run focused/full verification, documentation conventions, and diff checks; required final-head CI remains pending.
- [ ] After merge and exact-SHA deployment, issue exactly one fresh same-digest v81 plan-only request and record safe terminal evidence.

## Acceptance criteria

- [x] Proposal wrappers are removed only when there are no sibling fields or every sibling exactly duplicates an inner field/value; no mismatched content is discarded.
- [x] The maximum depth is explicit and bounded; exceeding it and mismatched siblings produce distinct fixed, value-free diagnostic categories.
- [x] The normalized inner proposal still passes the unchanged strict typed contract; no authorization, policy, approval, or execution behavior changes.
- [x] Focused/full verification, Ruff, documentation conventions, diff checks, and required final-head CI pass.
- [ ] The post-deploy v81 request yields a valid safe artifact with cost/policy evidence or a safe terminal failure without customer approval or execution.

## Acceptance status

Draft PR #627 is open at implementation head `3029b59857d7b6533320c8ec8e45cf824cbf2f62`; implementation and regression coverage are complete. Focused verification passes 248 tests, full verification passes 2,245 tests, documentation conventions pass, and `git diff --check` is clean. All seven final-head CI checks passed in run `46667783078`. Merge, exact-SHA deployment, and the single v81 hosted result remain pending.

## Tests / validation performed

- Focused: `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv/bin/pytest -q tests/test_terraform_generation.py tests/test_queue_and_model_gateway.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py` — 248 passed.
- `python3 scripts/check_doc_conventions.py` — passed.
- `git diff --check` — passed.
- `make VENV=/Users/adewale/Projects/davdeploy/.venv verify` — 2,245 tests passed; Ruff, Actions configuration, OpenAPI, and Compose checks passed (one existing Starlette/httpx deprecation warning).
- Final-head CI run `46667783078` passed all seven required checks on implementation head `3029b59857d7b6533320c8ec8e45cf824cbf2f62`; the final ticket-only update will receive its own required CI run.
- `docs/test/test626.md` records the v80 safe terminal failure.

## Evidence files produced

- `docs/test/test626.md` records the v80 failure.
- `docs/test/test627.md` will record the post-deploy v81 plan-only request.

## Boundaries

Do not access raw model output, raw Terraform plan/state, secrets, or signed URLs. Do not approve or execute the customer workload. Do not make another Nova request until PR #627 is merged and its exact main SHA is deployed.

## Follow-up work

If v81 still fails, use only the fixed structural classification and sanitized field counters to choose the next repair. Continue toward the valid costed/policy-checked saved-plan gate; no customer approval or apply is authorized by this plan-only path.
