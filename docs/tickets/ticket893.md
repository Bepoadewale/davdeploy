# ticket893: move the spend alerts grant to a managed policy

PR: #893
Branch: fix/spend-assume-managed-policy

## Problem / goal
The deploy of #891 failed: `PutRolePolicy` on `davdeploy-api` returned `LimitExceeded: Maximum policy size of 10240 bytes exceeded`. The role's inline policies already totalled about 10,130 bytes, and the new spend assume-role statement went over.

## Current repo state
Earlier grants that would not fit, such as the Nova exact-plan apply policies, are managed policies. The operations bootstrap creates them, and the control plane only attaches them.

## Research / references used
- The IAM quota: the aggregate inline policy size per role is 10,240 bytes; managed policies are not counted.
- `terraform-operations-bootstrap/main.tf`: the existing `nova-*` managed policies.

## Work planned for the PR
- The bootstrap creates `davdeploy-api-spend-alerts`: `sts:AssumeRole` on `davdeploySpend-*`, only with the session name `davdeploy-spend-*`.
- The control plane attaches it and drops the inline statement.
- The test now checks the statement in the bootstrap policy.

## Acceptance criteria
The control-plane apply succeeds, and `davdeploy-api` may assume spend roles only with the spend session name.

## Acceptance status
The bootstrap was planned and applied: 1 to add, 0 to change, 0 to destroy. The control-plane deploy follows the merge.

## Tests / validation performed
- `pytest tests`: 3286 passed.
- `make lint`: passed.
- `terraform plan` and `terraform apply` of the operations bootstrap: created `aws_iam_policy.api_spend_alerts` only.

## Evidence files produced
None.

## Boundaries
No permission is widened; the same statement moves to a different policy.

## Follow-up work
None.
