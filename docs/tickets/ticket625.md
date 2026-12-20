# ticket625

PR: #625 — extend bounded Nova envelope recovery
Branch: `fix/nova-envelope-repair-cap-625`

## Problem / goal

The first unmet hosted gate remains a valid, costed, policy-checked saved plan. The v78 request used four attempts and ended with one safe root-level `extra_forbidden` diagnostic. Permit one additional bounded complete-proposal attempt, within the existing 120-second deadline, and test fifth-attempt recovery and cap enforcement. Keep all strict validation and approval/execution controls unchanged.

## Current repo state

- Backend main `3e7c7ffb71d0045454beb69bbfe488395d4bcc12` is deployed and healthy; six Lambda package hashes match its exact KMS-encrypted release object, and the Nova runner read is scoped to that release key.
- Hosted run `1e19bdec-73b6-4392-954c-147a68ad78b9`, prompt `terraform-nova2-contract-v78`, failed before artifact creation after 4 attempts/3 repairs. Safe diagnostics: 50,551 input / 11,460 output tokens, 59,279 ms, cost unavailable, failure `proposal_invalid`; final feedback had one `extra_forbidden` at `proposal`.
- Customer revision `f83dd0dd-ec06-48cb-b917-50f118d3626f` remains submitted, decision null, `UNEXECUTED_APPROVAL_ONLY`. No artifact, CodeBuild/Terraform plan, customer approval, apply, or destroy resulted.
- Raw Nova output and Terraform plan/state bytes were not accessed.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py`: attempt cap, total deadline, strict envelope unwrapping, and sanitized validation guidance.
- `apps/api/src/davdeploy/service.py`: hosted product generator cap.
- `tests/test_terraform_generation.py` and `tests/test_customer_plan_review.py`: repair cap and product service behavior.
- `docs/test/test624.md`: v78 hosted failure evidence.

## Work planned for the PR

- [x] Permit up to five semantic attempts within the unchanged 120-second generation deadline.
- [x] Configure the hosted product service for five attempts and bump prompt identity to v79.
- [x] Add a regression proving recovery when the first four responses are invalid, with sanitized feedback and unchanged trusted context.
- [x] Test the configured attempt cap and retain deadline fail-closed coverage.
- [x] Run focused/full verification, documentation conventions, and diff checks; CI `46651478598` passed all seven jobs on implementation head `46f24a61eb359f320060731e5631dea1276a0001`.
- [x] After merge and exact-SHA deployment, make exactly one fresh same-digest v79 plan-only request and record its safe terminal evidence in `docs/test/test625.md`.

## Acceptance criteria

- [x] A fifth bounded attempt can recover the proposal without relaxing the typed contract, changing trusted context, or altering approval gates.
- [x] No more than five attempts occur, and the existing total deadline still bounds the run.
- [x] The v79 hosted request ended in a safe terminal failure without customer approval or execution; the valid saved-plan gate remains unmet.
- [x] Focused/full tests, docs conventions, and diff checks pass; required CI checks are attached to PR #625.

## Acceptance status

PR #625 merged as `cec11d341ffeb74d82ef8f82c945307f37be4161` after exact-head CI and deployed through protected plan `46655363741` / apply `46656603221`. The v79 request failed safely as recorded in `docs/test/test625.md`; the valid costed/policy-checked saved-plan gate remains unmet. PR #626 addresses the new sanitized resource-shape feedback. No customer approval or execution occurred.

## Tests / validation performed

- Focused suite: `/Users/adewale/Projects/davdeploy/.venv/bin/pytest -q tests/test_terraform_generation.py tests/test_queue_and_model_gateway.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py` — 244 passed.
- Full verification: `make VENV=/Users/adewale/Projects/davdeploy/.venv verify` — 2,241 tests passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose configuration passed.
- `python3 scripts/check_doc_conventions.py` and `git diff --check` passed.
- Required GitHub CI run `46651478598` passed all seven jobs for implementation head `46f24a61eb359f320060731e5631dea1276a0001`.

## Evidence files produced

- This ticket.
- `docs/test/test624.md` records the v78 failure.
- `docs/test/test625.md` records the post-deploy v79 plan-only run.

## Boundaries

Keep strict envelope parsing, typed validation, sanitization, policy, and approval/execution controls unchanged. Do not access raw model output, raw Terraform plan/state, secrets, or signed URLs. Do not approve or execute the customer workload. Do not call Nova until this PR is merged and its exact main SHA is deployed.

## Follow-up work

The v79 failure is documented with safe diagnostic counters only. PR #626 adds missing required-field feedback and tests the combined wrapper/resource shape case; customer approval and apply remain separate gates.
