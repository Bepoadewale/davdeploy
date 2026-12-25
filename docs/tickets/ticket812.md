# ticket812: name the container image builder inside the deploy role's nova scope

PR: https://github.com/Bepoadewale/davdeploy/pull/812
Branch: `fix/container-image-builder-name`

## Problem / goal
The PR #811 deploy (run 51852149894) failed. The GitHub deploy role may only
create CodeBuild log groups named `/aws/codebuild/davdeploy-nova-*`, so
`/aws/codebuild/davdeploy-container-image-build` was denied with AccessDenied
on logs:CreateLogGroup.

## Current repo state
The builder is named `davdeploy-container-image-build`. The deploy role's
inline policies are close to IAM's 10,240-byte limit and deliberately use one
`davdeploy-nova-*` pattern.

## Research / references used
- `terraform-operations-bootstrap/main.tf` statements `NovaPlanOnlyLogs` and
  `CodeBuildProjectLifecycle`, and the role/PassRole `davdeploy-*` scope.

## Work planned for the PR
Rename the project, its role and its log group to
`davdeploy-nova-container-image-build`. The existing grants then cover them
without widening the deploy role.

## Acceptance criteria
The control-plane deploy creates the builder.

## Acceptance status
Met when the follow-up deploy succeeds.

## Tests / validation performed
terraform-validate; the image build tests.

## Evidence files produced
None.

## Boundaries
No permission changes.

## Follow-up work
None.
