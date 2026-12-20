# ticket631

Branch: `fix/nova-v84-combined-secret-feedback-631`
PR: #631 — repair combined RDS secret-reference and proposal-field feedback

## Problem / goal

The sole hosted v84 plan-only request failed before artifact creation after five
semantic attempts. Bounded diagnostics reported two `invalid_secret_reference_location`
errors—one on an `aws_lambda_function` argument and one on an `aws_iam_role_policy`
argument—plus `extra_forbidden` at `proposal` without a classified issue. Improve the
fixed, value-free repair feedback for this combined case and classify the residual
proposal-field error. Preserve the full customer architecture and all strict validation,
cost, policy, approval, and execution boundaries. Never recover or print raw model output.

## Current repo state

- Deployed control-plane SHA is `26a65fe8a55f899bf3b8f16a0f7889084a4e3859`, prompt v84.
- PR #630 is merged and deployed. The v84 run
  `08e607ed-e2e9-4461-85e1-63572db6cc74` is terminal `FAILED` before artifact creation;
  do not replay it.
- Safe diagnostics are recorded in `docs/test/test630.md`.
- Source plan remains `APPROVAL_REQUIRED`. The latest review revision remains
  `UNEXECUTED_APPROVAL_ONLY`, decision null. No workload apply or destroy has occurred.
- PR #631 is a draft. Its bootstrap commit records v84 evidence; add this ticket before
  implementation begins. The ticket is now present before code changes.

## Research / references used

- `docs/test/test630.md`: exact safe v84 hosted failure evidence.
- `apps/api/src/davdeploy/terraform_generation.py`: prompt v84 combined secret guidance,
  proposal-envelope classification, normalization, and value-free validation feedback.
- `apps/api/src/davdeploy/generated_deployment_contract.py`: strict proposal and
  `managed_rds_secret_consumers` validation contract.
- `docs/test/test629.md` and `docs/tickets/ticket629.md`: prior safe v83 secret-location
  and wrapper failure history.

## Work planned for the PR

- [x] Inspect safe diagnostics and source paths. The residual `extra_forbidden` at
  `proposal` had no wrapper classification in the published diagnostics.
- [x] Add a fixed, value-free category/guidance for an unclassified extra `proposal` field.
- [x] Strengthen trusted normalization to relocate only an exact RDS secret reference
  bound by `managed_rds_secret_consumers` to the fixed Lambda environment and trusted IAM
  policy placeholder; mismatched references and model-authored policies remain for strict
  validation.
- [x] Clarify combined repair instructions and bump prompt identity to v85.
- [x] Add regression checks for unclassified proposal-field redaction, exact reference
  relocation, and preservation of original input.
- [ ] Run focused checks and record their results.
- [x] Record v84 safe evidence and reserve `docs/test/test631.md` for the one v85 hosted
  result.
- [ ] After review and CI, merge through the PR workflow, pass merged-main CI, deploy the
  exact SHA through the protected saved-plan control-plane flow, and make at most one
  fresh same-digest v85 plan-only request.

## Acceptance criteria

- [ ] The unclassified `extra_forbidden` at `proposal` receives a fixed safe category and
  instructions that do not assume whether arbitrary raw wrapper content is valid.
- [ ] Combined Lambda and role-policy secret-reference errors receive repair instructions
  that preserve the architecture and use only the declared typed secret-consumer path.
- [ ] Unsupported secret locations remain invalid; no arbitrary secret read, IAM policy,
  credential, resource, or customer requirement is silently removed or widened.
- [ ] Prompt identity and documentation identify v85; hosted result is recorded without
  raw Nova output or raw plan/state.
- [ ] A valid costed, policy-checked saved plan is produced, or the request fails safely
  before artifact creation with no customer workload execution.

## Acceptance status

Implementation is ready for review on draft PR #631. Trusted normalization, safe feedback
classification, prompt v85, regression checks, and the v84/v85 evidence files are in place.
Hosted v85 is not yet requested.

## Tests / validation performed

- `pytest -q tests/test_terraform_generation.py tests/test_customer_plan_review.py
  tests/test_nova_plan_runs.py` — 227 passed, one existing Starlette/httpx deprecation warning.
- Ruff on the four changed Python files — passed.
- Documentation convention checks and `git diff --check` — passed.
- Required GitHub CI remains the merge gate.

## Evidence files produced

- `docs/test/test630.md`: v84 safe failure.
- `docs/test/test631.md`: reserved for v85 hosted result.

## Boundaries

- Do not read or store raw Nova responses, prompt contents from provider logs, raw saved-plan
  bytes, or Terraform state.
- Never replay the accepted v84 request.
- Do not approve, apply, or destroy the customer workload while pursuing a plan-only gate.

## Follow-up work

Use only safe v85 feedback/artifact metadata to select the next step. If an artifact appears,
inspect its exact saved-plan identity, cost evidence, and policy result before any customer
decision boundary.
