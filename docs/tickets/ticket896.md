# ticket896: spend alerts in the deploy role's stack, one customer stack

PR: #896
Branch: feat/spend-in-deploy-role

## Problem / goal
The product owner: "put it in one stack. feel free to change the role. customers can always update stack", and "going forward, it's always going to be a single stack where it will be updated regularly". #891 added spend alerts as a separate `davdeploySpend-<connection>` role and stack. Older connections had to add that second stack.

## Current repo state
- The deploy role (`davdeployNovaApply-<connection>`) is verified by exact match, including its attached managed policies. Its inline policy is 10,223 bytes, just under AWS's 10,240-byte limit.
- An outdated role already produces a "role update" naming one stack and template.

## Research / references used
- `nova_apply_role_profile._verify_container_policy`: the exact set of attached policies.
- `terraform-operations-bootstrap`: the `davdeploy-api-spend-alerts` grant from #893. IAM policy descriptions are immutable (a change replaces the policy).

## Work planned for the PR
- The deploy role template gets a fourth managed policy, `davdeployNovaApplySpend-<connection>`: budgets `davdeploy-*` and the cost tag. It is rendered and verified like the others. The profile moves to v33, so existing roles are reported outdated and the customer gets one stack update.
- DavDeploy assumes the deploy role with the session name `davdeploy-spend-*` and a session policy equal to the spend policy, so that session can do nothing a deploy can.
- The broker grant now targets `davdeployNovaApply-*`, still only with the spend session name. The bootstrap was updated in place.
- An outdated role shows the budget state `ROLE_UPDATE_REQUIRED` with the same `role_update` (stack, template, parameters) the deploy check gives.
- `role_update` for a one-link connection now names its parent `davdeploy-Connect-<connection>` stack, with `ApplyTemplateUrl` set to the current deploy role template.
- Removed:
  - `customer-spend-role.yaml`;
  - the connect template's Spend nesting (restored to its pre-#891 content);
  - the `spend-alerts` access mode;
  - `aws_spend_template_url` and its workflow and runtime wiring.
- The published objects still referenced by stacks or links are retained: the #891 connect and spend-role templates, and the previous deploy-role template.

## Acceptance criteria
- A current deploy role passes verification, and spend alerts work through it.
- A role without the spend policy is outdated, with its one stack update named on both the deploy and spend pages.
- The template host plan only adds objects.

## Acceptance status
Met in tests and plans. A live check follows: the owner account's deploy role stack is updated by the publish, then a deploy, budget and teardown cycle runs.

## Tests / validation performed
- `pytest tests`: 3291 passed.
- `make lint`: passed. `make openapi-check`: matched.
- `aws cloudformation validate-template`: the deploy role and connect templates are valid.
- Template host plan: 1 to add (deploy role template `80f003aa…`), 0 to destroy.
- Bootstrap plan and apply: `aws_iam_policy.api_spend_alerts` updated in place.

## Evidence files produced
None.

## Boundaries
Existing customers' next deploy asks them to update their deploy role stack once, which the product owner accepted.

## Follow-up work
- Frontend: show the stack update in the spend panel, and the one-link parameters in the deploy page.
- Delete the owner account's `davdeploy-Spend-3964addb…` test stack.
- Delete the `AWS_SPEND_TEMPLATE_URL` variable.
