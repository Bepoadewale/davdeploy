# ticket663

PR: https://github.com/Bepoadewale/davdeploy/pull/663
Branch: `fix/nova-v111-secret-binding`

## Problem / goal

The v110 hosted Nova request failed before producing a proposal because it placed a secret reference in a Lambda argument and bound the managed RDS consumer to the wrong role-policy resource type. The goal is to fix this exact paired feedback in one complete repair instruction while preserving the graph and typed validation.

## Current repo state

Based on merged main after PR #662 (`1430179dfd1a047608b57275b0b8731c379f8043`). The first unmet hosted acceptance gate remains a valid, inspectable, costed, policy-checked hosted review-only plan.

## Research / references used

The terminal v110 run `e705cece-9ad6-46ca-ab64-b75a61414fc9` reported only sanitized categories: `invalid_secret_reference_location` for an `aws_lambda_function` at `lambda_other_argument`, plus `secret_consumer_binding_not_compiled` with `role_policy_resource_type_mismatch`. It produced no proposal, artifact, plan, pricing, or policy result. See the private ledger at `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`.

## Work planned for the PR

- Provide the same fixed repair guidance on both findings when this exact pair occurs.
- Clarify in the structured schema that `role_policy_resource_id` points to an existing inline `aws_iam_role_policy`.
- Keep strict typed validation; do not infer or rewrite resource IDs or graph edges.
- Add regression coverage and preserve review-only boundaries.

## Acceptance criteria

- [x] Both exact v110 findings receive one consistent, value-free repair instruction.
- [x] Binding guidance names an existing inline `aws_iam_role_policy`, not an `aws_iam_policy`.
- [x] Regression coverage protects the exact pair and schema contract.
- [x] Required GitHub checks passed on exact implementation head `8d8ab3a5` and evidence head `317b4162`.
- [ ] One post-release hosted review-only request reaches the first acceptance gate; the terminal v110 run is not replayed.
- [x] No customer decision, approval, workload apply, or destroy occurs.

## Acceptance status

Implementation and regression coverage passed all eight required hosted checks on code head `8d8ab3a5` in run `47436027971`; the evidence head `317b4162` passed all eight in run `47437136507`. Ticket bookkeeping head `c8341ce2` passed all eight checks in run `47438344836`. Protected release and the next single review-only request remain outstanding.

## Tests / validation performed

- Local test suites were not run, following the owner’s preference for the active Nova goal.
- `git diff --check` passed before push.
- First hosted CI run `47433883937` on `32deaab9`: docs conventions, cloud contracts, policy, secrets, supply-chain, and Terraform security passed. Python and local end-to-end failed at Ruff’s import-order check for the new test constant.
- Second hosted CI run `47434848640` on `1234046e`: docs conventions, cloud contracts, policy, secrets, supply-chain, and Terraform security passed. Python reported 2,345 passed and one failed assertion because the test expected different wording from the fixed guidance; end-to-end reached the same assertion. The expectation is corrected in the follow-up commit; final-head CI is pending.
- Final implementation-head CI run `47436027971` on `8d8ab3a5`: all eight required checks passed, including Python and local end-to-end. Python reported 2,346 passed, one Starlette deprecation warning, and no known vulnerabilities from pip-audit; the private `davdeploy` package was skipped because it is not published on PyPI.
- Evidence-head CI run `47437136507` on `317b4162`: all eight required checks passed.
- Ticket-bookkeeping head CI run `47438344836` on `c8341ce2`: all eight required checks passed.

## Evidence files produced

- `docs/test/test663.md` — sanitized terminal evidence for the prior hosted request and current execution boundary.
- `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md` — private project ledger.

## Boundaries

This PR prepares a control-plane release and one hosted review-only request. Stop at the first valid, inspectable, costed, policy-checked plan. No customer decision, approval, workload apply, or destroy is authorized by this goal.

## Follow-up work

After CI passes, merge the PR, verify merged-main CI, inspect and apply only the protected control-plane saved plan if its scope remains limited, run read-only Bedrock/IAM/configuration preflight, then submit at most one fresh hosted review-only request. Record the sanitized result and continue from the first unmet hosted acceptance gate.
