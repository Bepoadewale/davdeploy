# ticket872: A VM's destroy session names its tenant

PR: #872
Branch: fix/vm-teardown-suffix

## Problem / goal

The hosted VM teardown planned 14 deletes and passed preflight. The apply
runner then refused it before Terraform ran: "approved destroy plan has no
tenant-scoped apply session". `_teardown_suffix` finds the tenant in the
approved session from the data blueprints' bucket or the container
blueprint's ECS service. The VM session names neither, only its image
repository and log group.

## Current repo state

Two patterns: S3 bucket and ECS service.

## Research / references used

- Apply build for run dd70287a: `DavDeploy exact-plan apply did not complete
  (approved destroy plan has no tenant-scoped apply session)`. CloudTrail
  shows no EC2 or CloudFront call.

## Work planned for the PR

- Add the VM session's ECR repository pattern
  (`repository/davdeploy-<suffix>-*`). The suffix must still be unique.

## Acceptance criteria

- The VM, static site and data blueprints' destroy sessions all yield their
  suffix.

## Acceptance status

Met (unit test). The hosted VM teardown follows.

## Tests / validation performed

- `pytest`, with a parametrized test over the blueprints' sessions.
- `make lint`.

## Evidence files produced

None.

## Boundaries

- The suffix comes from the approved session only, never from state.

## Follow-up work

- Hosted VM teardown.
