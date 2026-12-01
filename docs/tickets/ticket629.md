# ticket629

PR: #629 — guide Nova repair for typed-root extras and misplaced secrets
Branch: `fix/nova-root-secret-repair-629`

## Problem / goal

The v82 plan-only run failed before artifact creation and was safely reconciled. Safe diagnostics
reported `extra_forbidden` at `proposal` with no fixed category, plus
`invalid_secret_reference_location` at `lambda_other_argument` on an `aws_lambda_function` and
`non_lambda_resource` on an `aws_iam_role_policy`. The run was also affected by
`provider_unavailable`; no raw model output was accessed, so do not infer the exact payload or
copy any values. Add a fixed value-free diagnostic and repair instruction for a `proposal` child
beside an already typed root. Make combined guidance explicitly address both misplaced secret
locations in one complete proposal. Preserve strict typed validation, the trusted
`managed_rds_secret_consumers` path, policy controls, and the customer approval/execution gates.

## Current repo state

- v82 run `4d1eda2f-a2c7-46d3-ae36-83f0210c3db4` was explicitly reconciled to terminal
  `FAILED` / `GENERATION_ATTEMPT_ABANDONED`; it must not be replayed.
- Safe diagnostics: `provider_unavailable`, 4 attempts / 3 retries, 39,103 input / 9,540 output
  tokens, 115,527 ms, cost unavailable. Feedback contained one root `extra_forbidden`, one
  `lambda_other_argument` secret-reference location, and one `non_lambda_resource` location.
- No artifact, CodeBuild build, Terraform plan, pricing/policy evidence, customer approval, apply,
  or destroy occurred.
- PR #628 is merged and exactly deployed. Its control-plane plan/apply runs were `46680998618` /
  `46682609935`; deployed SHA `09b13d869c3888a646e185f42a482f0e204660f8`.
- Draft PR #629 is open at ticket head `322b268f6479eb8840dc8688cd075240f33bae09`; all seven
  checks passed in CI run `46691912943` for this head. The current ticket update will get a fresh
  required CI run.

## Research / references used

- `docs/test/test628.md`: safe v82 terminal result and fixed diagnostic categories.
- `docs/tickets/ticket628.md`: implementation and deployment evidence for prompt v82.
- `apps/api/src/davdeploy/terraform_generation.py`: typed proposal validation, safe diagnostics,
  and bounded semantic repair behavior.

## Work planned for the PR

- [x] Add fixed category `proposal_wrapper_extra_child_on_typed_root`; guide removal of only the
  unknown child while preserving typed root fields.
- [x] Make secret-reference repair guidance explicitly handle both `lambda_other_argument` and
  `non_lambda_resource` on `aws_iam_role_policy` through the existing typed binding.
- [x] Bump prompt identity to v83; keep the current bounded attempt count and total deadline.
- [x] Add safe regression coverage for diagnostic category, repair guidance, and private-value
  redaction.
- [x] Record v82 evidence in `docs/test/test628.md` and close the prior ticket’s run status.
- [x] Run focused/full verification, documentation conventions, and diff checks; all seven checks
  passed in CI run `46691912943` for head `322b268f6479eb8840dc8688cd075240f33bae09`.
- [ ] After merge and exact-SHA deployment, issue exactly one fresh same-digest v83 plan-only
  request and record only safe evidence.

## Acceptance criteria

- [ ] Typed root plus an unrecognized `proposal` child receives fixed, value-free guidance that
  preserves root fields and never merges unknown child data.
- [ ] Combined feedback directs Lambda-argument and IAM-role-policy secret references to the
  supported `managed_rds_secret_consumers` binding; no model-authored policy or unsupported
  reference is accepted.
- [ ] Only a strict valid typed proposal can continue; policy, pricing, approval, and execution
  controls are unchanged.
- [ ] Focused/full verification, documentation conventions, diff checks, and final-head CI pass.
- [ ] One post-deploy v83 request yields a valid costed, policy-checked saved-plan artifact or a
  safe terminal failure without customer approval or execution.

## Acceptance status

Draft PR #629 is open at ticket head `322b268f6479eb8840dc8688cd075240f33bae09`. Focused generation tests pass 137 tests;
full `make verify` passes 2,249 tests, Ruff, Actions configuration, OpenAPI, and Compose.
Documentation conventions and diff checks pass. All seven CI checks passed in run `46691912943`;
this ticket-only update will receive a fresh CI run. Merge, exact-SHA deployment, and hosted v83
remain pending.

## Tests / validation performed

- Focused `tests/test_terraform_generation.py` — 137 passed.
- Full `make VENV=/Users/adewale/Projects/davdeploy/.venv verify` — 2,249 passed; Ruff, Actions
  configuration, OpenAPI, and Compose passed (one existing Starlette/httpx deprecation warning).
- `python3 scripts/check_doc_conventions.py` and `git diff --check` — passed.
- All seven required CI checks passed in run `46690562977` for head `c6859d072e0c04c4fb34d4a140a7af4897775c98`.
- All seven required CI checks passed in run `46691912943` for head `322b268f6479eb8840dc8688cd075240f33bae09`.

## Evidence files produced

- `docs/test/test628.md` records the post-deploy v82 safe failure.
- `docs/test/test629.md` will record the single post-deploy v83 result.

## Boundaries

Do not access raw Nova output, raw Terraform plan/state, secrets, or signed URLs. Do not replay
v82. Do not approve or execute the customer workload. Do not issue v83 until the PR is merged and
its exact main SHA is deployed.

## First unmet hosted gate

A valid, costed, policy-checked saved plan for the customer workload.

## Follow-up work

Use the v83 result's safe diagnostics to select the next narrow correction. If it produces an
artifact, inspect only allowlisted pricing, policy, workspace, and saved-plan metadata. Keep the
customer approval/apply/destroy boundary intact.
