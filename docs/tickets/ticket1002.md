# ticket1002: let the full container composition deploy and tear down

PR: #1002
Branch: worker-parameters-and-uploads-teardown

## Problem / goal
After #1001, the live hosted plan of the pinned fitness-backend with every add-on was approved (43 creates, priced up to $343 a month, permission check passed). Its apply then failed after creating 41 resources ("SSM DescribeParameters 400"). The teardown plan got no apply scope (BLOCKED_PLANNING_BOUNDARY), so the resources could not be removed through DavDeploy.

## Current repo state
- #968 dropped the "*" grant for ssm:DescribeParameters, which AWS authorizes only against "*". Terraform calls it to read a parameter back. The probe moved with it, so the check could not catch the gap.
- The apply scope refused every forced bucket deletion, but the uploads bucket is force-deletable by design so teardown can empty it.

## Research / references used
- Apply run a51b5d12 result: `SSM DescribeParameters 400`.
- Teardown plan run 3daa1d76: 41 deletes, customer_apply_access UNAVAILABLE.
- #968's diff: the only "*" grants it removed were this one and the task-definition pair fixed in #1001.

## Work planned for the PR
- Grant and probe ssm:DescribeParameters on "*" for a worker with a cache or a database.
- Teardown may force-delete exactly the tenant's own uploads bucket.
- The database's key and secret grants share one statement, keeping the worst-case region within STS's 2,048 bytes.

## Acceptance criteria
- The full composition's apply and teardown scopes build and pass simulation against the real apply role.
- No other bucket may be force-deleted.

## Acceptance status
Met against the real role: apply 232, teardown 232 and uploads-only 165 permissions verified. Apply policy 2,002 bytes; worst case (ap-southeast-2) 2,032.

## Tests / validation performed
- 3 new tests and 1 updated; 3 fail on main. Full suite: 3793 passed. make lint and the doc check passed.

## Evidence files produced
- None.

## Boundaries
- Session policy and probes. The customer stack is unchanged.

## Follow-up work
- Remove the 41 resources of the failed live apply through the fixed teardown, then deploy again.
