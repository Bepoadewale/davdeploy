# ticket989: a stopped apply holds its plan's Terraform lock for an hour

PR: #989
Branch: lock-holders-ended

## Problem / goal
Release 4's interruption drill (serverless-data, eu-west-1) stopped the apply build 34 seconds into Terraform. The apply correctly went to RECONCILIATION_REQUIRED APPLY_BUILD_FAILED. Its Terraform lock stayed: an apply build's state credential is bound to the plan run, so the lock names the plan run and the plan build, and the plan build had SUCCEEDED long before. The recovery plan (build 74c44409) and the teardown plan (93d0ff8a) both failed TERRAFORM_PLAN_REJECTED until the lock's hour-long expiry.

## Current repo state
- A lock is reclaimed only after it expires, and the expiry is the credential's, at least 20 minutes and here an hour.

## Research / references used
- terraform_state_locks row for state 3cdb24fc: run 23e126b3 (the plan), build davdeploy-nova-plan-only:7cef59c2 (SUCCEEDED), created during apply build 92ddc4af.

## Work planned for the PR
- Before its expiry, a lock is released only when CodeBuild reports, for the exact project, that its plan build and every apply build of that plan have ended, and no apply of that plan is still being dispatched. Otherwise nothing changes and the caller gets the usual 423.

## Acceptance criteria
- A stopped apply's lock is released at the next lock attempt; a lock with a running, dispatching or unreported holder stays.

## Acceptance status
Met in tests; live after deploy.

## Tests / validation performed
- tests/test_terraform_lock_holders_ended.py: 6 cases; the release case fails on the old code.
- Full suite: 3749 passed. make lint passed.

## Evidence files produced
- None.

## Boundaries
- Expired locks keep their exact-owner rules.

## Follow-up work
- The plan failure says only "Terraform plan rejected"; a held lock could be named.
