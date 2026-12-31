# ticket991: a stopped apply's resources were left outside the state

PR: #991
Branch: apply-stop-saves-state

## Problem / goal
In Release 4's interruption drill, the stopped apply build (92ddc4af) logged "Failed to save state … Error releasing the state lock". CodeBuild reports STOPPED at once, the worker then records APPLY_BUILD_FAILED, and apply state credentials were accepted only while the run was BUILD_STARTED and the build IN_PROGRESS. So Terraform's own final write on shutdown was refused. The bucket, table, role, log group and HTTP API it had created stayed outside the state; the recovery apply failed with AlreadyExists on all four services and the teardown removed only what the recovery had added.

## Current repo state
- #989 and #990 release the stranded lock; the lost state remained.

## Research / references used
- Build 92ddc4af log; terraform_state_writes for state 3cdb24fc (none from that build); recovery diagnostics: CloudWatch Logs CreateLogGroup 400, DynamoDB CreateTable 400, IAM CreateRole 409, S3 CreateBucket 409.

## Work planned for the PR
- `apply_build_may_still_save_state`: for 5 minutes after an APPLY_BUILD_FAILED is recorded, the build's own exact credential is accepted with CodeBuild status IN_PROGRESS or STOPPED.
- The early lock release from #989 waits out the same window, so it never takes the lock from a build that is still saving.

## Acceptance criteria
- A stopped apply's final state write and unlock are accepted within the window, refused after it; the lock is not released early inside it.

## Acceptance status
Met in tests; the live drill is re-run after deploy.

## Tests / validation performed
- Route-level authorization case in test_terraform_state.py and a lock case in test_terraform_lock_holders_ended.py; both fail on the old code. Full suite: 3752 passed. make lint passed.

## Evidence files produced
- None.

## Boundaries
- Only the exact stopped build's unexpired, unrevoked credential; plan credentials are unchanged.

## Follow-up work
- A build killed without a shutdown (FAULT, host loss) still cannot save; recovery then needs a person to import or delete what it created.
