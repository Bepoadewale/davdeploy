# PR ticket

## Goal

Resolve the paired v110 hosted Nova proposal failure involving a misplaced Lambda secret reference and an invalid inline role-policy binding, while preserving the existing graph and fail-closed typed contract.

## Current repo state

Based on merged main after PR #662 (`1430179dfd1a047608b57275b0b8731c379f8043`). The first unmet hosted gate remains a valid, inspectable, costed, policy-checked review-only plan.

## Research and references

The terminal v110 run reported only sanitized categories: `invalid_secret_reference_location` at a Lambda argument (`lambda_other_argument`) and `secret_consumer_binding_not_compiled` with `role_policy_resource_type_mismatch`. No proposal or plan was produced. See `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`.

## Work planned for the PR

- Add a fixed combined repair instruction for the exact paired findings.
- Clarify the structured-output binding fields enough to name the required existing inline policy type, staying within the schema-size guard and Bedrock-supported subset.
- Add hosted-CI regression coverage and PR-numbered evidence.
- Keep resource graph and IDs unchanged; preserve strict validation and review-only execution boundary.

## Acceptance criteria

- [ ] Both findings receive one consistent, value-free repair instruction.
- [ ] Binding guidance requires an existing `aws_iam_role_policy`, not `aws_iam_policy`.
- [ ] Regression coverage protects the exact pair and schema contract.
- [ ] Required GitHub checks pass on the final PR head.
- [ ] One post-release hosted review-only request reaches the next acceptance gate; never replay the terminal v110 run.
- [ ] No customer decision, approval, workload apply, or destroy occurs.

## Validation performed

No local test suite will be run for the active Nova goal. Required GitHub-hosted CI will provide code validation.

## Evidence files

- `docs/test/test<PR>.md`
- `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`

## Boundaries and follow-up

Only the control-plane release needed for the hosted review-only gate is in scope. Stop at the first valid inspectable, costed, policy-checked plan. Any workload decision/apply/destroy remains outside scope.
