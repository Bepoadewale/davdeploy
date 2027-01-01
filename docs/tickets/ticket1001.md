# ticket1001: let the full container composition pass its permission check and be priced

PR: #1001
Branch: worker-apply-preflight

## Problem / goal
After #1000, the live hosted plan of the pinned fitness-backend with every add-on (run f2cf24c3) had an apply scope, but was still blocked. Its permission preflight was UNVERIFIABLE ("IAM permission simulation failed") and its pricing INCOMPLETE (s3_object_lock_unpriced on the uploads bucket).

## Current repo state
- Simulation batches were capped at 20 resources, with no limit on actions times resources. IAM refuses more than 1,000 pairs (InvalidInput).
- Since #968, the worker's task-definition reads and deregistration were granted only on tenant ARNs. AWS authorizes both only against "*" (the service reference lists no resource type).
- The upload probe checked s3:GetObject, which the deploy role's ceiling does not allow and the deploy never uses.
- The uploads bucket did not declare object_lock_enabled, so its value was unknown at plan time.

## Research / references used
- The customer's real apply role, simulated directly with the full plan's session policy.
- AWS service reference ecs.json: DescribeTaskDefinition and DeregisterTaskDefinition have no resource types.

## Work planned for the PR
- Cap each simulation at 1,000 action-resource pairs.
- Grant and probe the two task-definition actions on "*" for a worker.
- Probe only the object actions teardown uses.
- The bucket and its objects share one tenant-prefix grant, which keeps the session within STS's 2,048 bytes.
- The uploads bucket declares object_lock_enabled false.

## Acceptance criteria
- The full composition's session policy fits in 2,048 bytes and passes simulation against the real apply role.
- The uploads bucket is priced.

## Acceptance status
Met against the real role: full composition 231 permissions verified (2,012 bytes); uploads only 165 verified.

## Tests / validation performed
- 3 new tests and 1 updated, all 4 failing on main. Full suite: 3790 passed. make lint and the doc check passed.

## Evidence files produced
- None.

## Boundaries
- Session policy, simulation and blueprint. The customer stack is unchanged.

## Follow-up work
- A replan request retried while its first attempt is still running gets a 409 instead of that attempt's result.
