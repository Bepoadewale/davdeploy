# ticket623

PR: #623 — improve bounded Nova proposal repair recovery  
Branch: `fix/nova-bounded-repair-623`

## Problem / goal

The first unmet hosted gate is still a valid, costed, policy-checked saved plan. The post-v76, same-digest plan-only attempt failed strict proposal validation after its one repair. Allow one additional semantic repair within the existing total generation deadline, preserve all strict validation and approval/execution boundaries, and add tests proving both recovery and bounded failure.

## Current repo state

- Backend main `69f7da1f45dabb718e81215e9748fd788c208d92` is deployed and healthy; exact Lambda packages and Nova runner package access were verified.
- Hosted run `caaa7cb4-3900-431c-b677-2517d55e5c3a`, prompt `terraform-nova2-contract-v76`, failed before artifact creation. Safe diagnostics: 2 attempts/1 repair, 25,153 input / 6,267 output tokens, 30,613 ms, cost unavailable, failure `proposal_invalid`; counts were `extra_forbidden` at `proposal` once, `string_pattern_mismatch` at `resources[*].resource_id` twice, `value_error` at `resources[*]` once, and `value_error` at `resources[*].arguments` once.
- Customer revision `747e2ee9-c2a2-44f0-95a9-c84aac28b06f` remains decision-null and `UNEXECUTED_APPROVAL_ONLY`; no artifact, Terraform plan, approval, apply, or destroy resulted.
- Validation is strict and the generator already allows at most three semantic attempts and a bounded total deadline. The default currently permits two attempts.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py`: generator attempt cap, total deadline, and sanitized feedback flow.
- `tests/test_terraform_generation.py`: bounded retry, safe diagnostics, and successful semantic repair cases.
- Hosted evidence is limited to run metadata and safe diagnostic counts; raw Nova output and plan/state bytes were not accessed.

## Work planned for the PR

- [ ] Permit one extra complete-proposal semantic repair by default (three total attempts maximum), while retaining the existing total generation deadline and configurable 1–3 attempt cap.
- [ ] Bump the prompt version so persisted run evidence identifies the changed generation behavior.
- [ ] Add a regression where the first two outputs are invalid and the third is valid, and prove repair feedback stays sanitized and trusted context stays fixed.
- [ ] Keep a regression proving terminal failure after the configured attempt cap and deadline remains bounded and safe.
- [ ] Run focused and full validation, docs conventions, and diff checks; record exact-head CI before merge.
- [ ] After merge and exact-SHA control-plane deployment, make exactly one fresh same-digest plan-only attempt and record safe terminal evidence in `docs/test/test623.md`.

## Acceptance criteria

- [ ] A third semantic attempt can recover a proposal rejected on the first two attempts, without changing strict typed validation, trusted context, or the approval gate.
- [ ] No more than three semantic attempts occur, and the existing total deadline still bounds the operation.
- [ ] The hosted run produces a valid saved plan with cost and policy evidence, or records a safe terminal failure without customer approval or execution.
- [ ] Focused tests, full repository verification, documentation conventions, diff checks, and all required final-head CI jobs pass.

## Acceptance status

Draft PR opened from a bootstrap commit. The v76 failure is recorded; implementation and validation are pending.

## Tests / validation performed

- Not yet run for this PR.

## Evidence files produced

- This PR ticket.
- `docs/test/test623.md` will record the post-deploy hosted plan-only attempt and its evidence. No raw model output, Terraform plan/state bytes, secrets, or signed URLs will be included.

## Boundaries

Keep contract validation, normalizers, policy evaluation, approval, and customer execution fail-closed. Do not access raw model output, raw Terraform plan/state, secrets, or signed URLs. Do not approve or execute the customer workload. Do not issue a hosted Nova request until this PR is merged and its exact main SHA is deployed.

## Follow-up work

If the hosted run remains invalid, use the next safe diagnostic counts to open another focused PR. Continue until a valid saved plan passes cost and policy gates; customer approval and apply remain a separate explicit gate.
