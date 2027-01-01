# ticket994: adopt what a hard-stopped apply created but never recorded

PR: #994
Branch: adopt-unrecorded-resources

## Problem / goal
Release 4 B8. In the interruption drill's third run, CodeBuild ended the apply 13 s after it created a DynamoDB table, with no shutdown window. The state recorded nothing, the recovery plan planned all 20 creates again, and its apply failed with AlreadyExists on S3, DynamoDB, IAM and CloudWatch Logs. The five orphans had to be deleted by hand.

## Current repo state
- #989–#992 release the lock and accept a stopping build's final state write, which covers a graceful stop only.

## Research / references used
- Drill run 3: build 89502019 (no log or state request after the stop); table created 22:13:18 UTC; recovery apply db14d709 failed.
- The plan session already reads bucket, table, role, log group, function, queue, API and repository tags for refresh.

## Work planned for the PR
- `plan_adoption`: for each create in an apply plan, look up the exact planned identity with the plan session; import what carries this deployment's DavDeployProject tag; stop the plan when a planned name is held by a resource without it.
- The runner re-plans with the import blocks only when something is adopted.
- docs/architecture/interrupted-apply-recovery.md.

## Acceptance criteria
- Owned resources are imported by their own IDs; unowned ones stop the plan; nothing the state records is looked up; a normal plan runs once.

## Acceptance status
Met in tests; live drill after deploy.

## Tests / validation performed
- tests/test_plan_adoption.py: 17 cases. Full suite: 3769 passed. make lint passed.

## Evidence files produced
- None.

## Boundaries
- Eight top-level resource types; settings resources are re-applied in place.

## Follow-up work
- Other blueprints' top-level types (databases, caches, user pools) if a drill shows them orphaned.
