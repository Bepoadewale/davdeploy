# ticket898: the deploy role's ceiling admits spend alerts

PR: #898
Branch: fix/spend-ceiling

## Problem / goal
After #897 the deploy check passed live, but the spend sync through the deploy role still got AccessDenied. The project's limit read `ROLE_UPDATE_REQUIRED`. The role's inline policy ends with a `Deny` on every action outside a fixed list (`NotAction`), which applies to every session of the role. Budgets and Cost Explorer were not on that list.

## Current repo state
The inline policy was 10,231 bytes for the longest connection ID; AWS's limit is 10,240.

## Research / references used
`aws iam simulate-principal-policy` for `davdeployNovaApply-3964addb…` gave `budgets:ModifyBudget explicitDeny`. The same simulation for `davdeploy-api` assuming the role as `davdeploy-spend-*` gave `allowed`.

## Work planned for the PR
- The ceiling admits `budgets:*` and `ce:*`. Neither service has resource-based policies, so a wildcard there can't widen access past the spend policy's allows (the same reasoning as the existing `ec2:*` and `rds:*`).
- To make room without widening anything: `iam:GetRole*` replaces exactly `GetRole` and `GetRolePolicy`, and `iam:List*RolePolicies` replaces exactly `ListRolePolicies` and `ListAttachedRolePolicies`. The size is now 10,201 bytes.
- Profile v34. The template is re-rendered, and the `2fea5a4a…` template is retained.

## Acceptance criteria
The ceiling admits the four spend actions; the IAM patterns match no other IAM role actions; the live spend sync succeeds.

## Acceptance status
Met in tests. The live cycle runs after publish.

## Tests / validation performed
- `pytest tests`: 3293 passed. `make lint`: passed. `make openapi-check`: matched.
- `validate-template`: valid.
- Template host plan: 1 to add, 0 to destroy.

## Evidence files produced
None.

## Boundaries
No allow changes. The ceiling widens only to two services without resource-based policies.

## Follow-up work
None.
