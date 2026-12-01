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
- [x] The post-deploy v81 request ended in a safe terminal failure without customer approval or execution; the valid saved-plan gate remains unmet.

## Acceptance status

PR #627 merged as `b2231f0a904e1842d0d0846fbae2b46006b1de02` after all seven final-head checks passed in run `46668721132`; merged-main CI `46669705686`, protected plan `46670726143`, and exact-plan apply `46672282692` succeeded. The single v81 hosted request failed safely before artifact creation as recorded in `docs/test/test627.md`. Follow-up PR #628 handles the residual wrapper shape that v81's safe diagnostics did not classify; the saved-plan gate remains unmet.

## Tests / validation performed

- Focused: `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv/bin/pytest -q tests/test_terraform_generation.py tests/test_queue_and_model_gateway.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py` — 248 passed.
- `python3 scripts/check_doc_conventions.py` — passed.
- `git diff --check` — passed.
- `make VENV=/Users/adewale/Projects/davdeploy/.venv verify` — 2,245 tests passed; Ruff, Actions configuration, OpenAPI, and Compose checks passed (one existing Starlette/httpx deprecation warning).
- Final-head CI run `46668721132` passed all seven required checks on head `c59dc439667956d48ee36310a923aaf3a4c84c33`; merged-main CI run `46669705686` passed all seven checks on merge SHA `b2231f0a904e1842d0d0846fbae2b46006b1de02`.
- Hosted v81 result is recorded in `docs/test/test627.md`: run `9421b2a4-5d32-4946-98b9-9a1c8c5f4bbc`, safe terminal failure before artifact creation.
- `docs/test/test626.md` records the v80 safe terminal failure.

## Evidence files produced

- `docs/test/test626.md` records the v80 failure.
- `docs/test/test627.md` records the post-deploy v81 plan-only request.

## Boundaries

Do not access raw model output, raw Terraform plan/state, secrets, or signed URLs. Do not approve or execute the customer workload. Do not make another Nova request until PR #627 is merged and its exact main SHA is deployed.

## Follow-up work

V81 returned `extra_forbidden` at `proposal` without either existing safe wrapper classification. PR #628 adds a fixed classification for a residual wrapper whose inner shape does not contain recognized typed proposal fields. Continue toward the valid costed/policy-checked saved-plan gate; no customer approval or apply is authorized by this plan-only path.
