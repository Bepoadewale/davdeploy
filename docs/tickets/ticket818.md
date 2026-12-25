# ticket818: container teardown reads its tenant from the approved service scope

PR: https://github.com/Bepoadewale/davdeploy/pull/818
Branch: `fix/container-teardown-suffix`

## Problem / goal
The hosted container teardown (run 991ea9ec, 13 deletes) stopped before
Terraform with "approved destroy plan has no tenant-scoped apply session". The
apply runner found the tenant suffix only through the data blueprints' bucket
ARN. The container session policy has no bucket, so no container deployment
could be torn down.

## Current repo state
`_teardown_suffix` matched `arn:aws:s3:::davdeploy-<account>-<suffix>*` only.

## Research / references used
The apply CodeBuild log for run 991ea9ec and `_container_scope_policy`.

## Work planned for the PR
`_teardown_suffix` also matches the container scope's
`arn:aws:ecs:<region>:<account>:service*/default/davdeploy-<suffix>*`.
Exactly one suffix is still required.

## Acceptance criteria
A container session policy gives its suffix. An empty policy is still refused.

## Acceptance status
Met in tests.

## Tests / validation performed
- Full suite: 2869 passed.
- Lint and pyright.

## Evidence files produced
None.

## Boundaries
Nothing was destroyed by the failed run: it stopped before Terraform.

## Follow-up work
Deploy, then re-run the hosted teardown.
