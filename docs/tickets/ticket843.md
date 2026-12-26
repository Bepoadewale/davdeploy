# ticket843: the inline apply ceiling exempts the cache's ElastiCache and SSM actions (role profile v19)

PR: https://github.com/Bepoadewale/davdeploy/pull/843
Branch: `fix/ceiling-cache-services`

## Problem / goal
The hosted worker + cache plan (25 creates) failed its permission preflight with `PERMISSION_GAP`. Every `elasticache:*` action on the tenant's cache, and every `ssm:*` action on its endpoint parameter (and `ssm:DescribeParameters`), was an `explicitDeny`. #839 put these allows in the container managed policy. The inline ceiling's catch-all Deny, though, exempts only the services the managed policy covers (CloudFront, EC2, ECR, ECS, RDS), and elasticache and ssm were not among them.

## Current repo state
- Role profile v18. Its inline Deny `NotAction` lacks `elasticache:*` and `ssm:*`.

## Research / references used
- The hosted preflight result of the worker + cache plan: 15 missing permissions, all `explicitDeny`.

## Work planned for the PR
- Add `elasticache:*` and `ssm:*` to the inline Deny's exemptions. The managed container policy still grants only the serverless cache actions and `parameter/davdeploy-*`, and the session scope narrows both to the tenant.
- Role profile v19; re-render the customer apply template.
- Test: for every cache variant, no simulated action falls under the inline catch-all Deny.

## Acceptance criteria
- No cache variant's probe action is matched by the inline Deny.

## Acceptance status
Met in tests. The hosted preflight follows the template publish.

## Tests / validation performed
- `pytest -q`: 3065 passed.
- `make lint` and `pyright`: passed.

## Evidence files produced
None.

## Boundaries
- None.

## Follow-up work
- Publish the template, update the apply stack, re-run the worker + cache deploy.
