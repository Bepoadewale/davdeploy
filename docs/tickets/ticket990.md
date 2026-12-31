# ticket990: a retried plan run strands its own Terraform lock

PR: #990
Branch: lock-retried-plan

## Problem / goal
After #989 was deployed, the Release 4 drill's recovery plan still failed. A failed plan run is retried in place and records its new build (e52ad594), while the stranded lock still names the build that took it (7cef59c2). The release required the two to match, so it declined before expiry and would have refused with 409 after expiry, so the lock would never be released.

## Current repo state
- #989 releases a lock when every build that could hold it has ended, but identifies the plan's holder by the run's current build.

## Research / references used
- terraform_state_locks for state 3cdb24fc: build 7cef59c2; generated_plan_runs 23e126b3: build e52ad594, state FAILED.

## Work planned for the PR
- The holder is the lock's own build id, verified with CodeBuild for the plan project, before and after expiry.

## Acceptance criteria
- The lock of a stopped apply is released after its plan run has been retried, before and after expiry.

## Acceptance status
Met in tests; live after deploy.

## Tests / validation performed
- Two new cases in tests/test_terraform_lock_holders_ended.py; both fail on the old code. Full suite: 3751 passed. make lint passed.

## Evidence files produced
- None.

## Boundaries
- A retried run cannot use an older build's state credential, which is bound to the exact build.

## Follow-up work
- None.
