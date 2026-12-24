# ticket771: judge a destroy-only plan by what it deletes, in the policy and in pricing

PR: https://github.com/Bepoadewale/davdeploy/pull/771
Branch: `fix/policy-destroy-inventory`

## Problem / goal

The first hosted destroy plan (gate 6, after #769) failed with `PLAN_POLICY_DENIED`. Reproducing it locally with `terraform plan -destroy` against the live state (20 to destroy) showed:

- `plan_resource_inventory_mismatch` and nine `resource_ownership_record_invalid`: both checks compare against `planned_values`, which a destroy plan leaves empty.
- Once the policy was fixed, pricing returned `INCOMPLETE` with `dynamodb_usage_assumptions_stale`: the persisted assumptions describe the table this plan removes.

## Current repo state

- `main` after #770.

## Research / references used

- Terraform's destroy plan JSON: `planned_values.root_module` is `{}`; the deleted resources are in `prior_state`.
- Pricing already prices each delete as `REMOVED_FROM_POST_APPLY_STEADY_STATE`. The policy's ownership check already reads `before` tags for deletes.

## Work planned for the PR

- Policy: when every managed change is `["delete"]` and nothing is planned to remain, the inventory is the prior state's managed resources. They must match the deletes exactly, or the plan fails closed. The proposal-inventory and untagged-record checks then apply unchanged.
- Pricing: in that case only, `*_usage_assumptions_stale` findings are dropped. Nothing remains, so the estimate is $0. A plan that keeps resources is still blocked by stale assumptions.

## Acceptance criteria

- [x] Tests: a destroy-only plan returns `REVIEW_REQUIRED` with only the destructive-change review; a delete missing from the prior state fails closed; a partial prior state is still an inventory mismatch; destroy pricing is COMPLETE at $0; stale assumptions still block a kept plan. The three destroy tests fail without the fix.
- [x] The real destroy plan, evaluated locally: policy `REVIEW_REQUIRED` (`destructive_change_requires_review` only); pricing `COMPLETE`.
- [ ] PR-head CI passes.
- [ ] Hosted gate 6.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,721 passed), `make lint` and `pyright`.

## Evidence files produced

- `docs/tickets/ticket771.md`

## Boundaries

- Only destroy-only plans are affected. Mixed plans keep every existing check.

## Follow-up work

- Hosted gate 6, then record the teardown calls into the permission contract.
