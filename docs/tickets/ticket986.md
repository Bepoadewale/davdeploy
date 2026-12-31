# ticket986: container permission check reports a false GetCallerIdentity gap

PR: #986
Branch: container-probe-caller-identity

## Problem / goal
Every container deploy's permission check fails with PERMISSION_GAP for `sts:GetCallerIdentity` on `*`. #968 removed the action from the container session policy (to fit STS's 2,048 characters), but `container_simulation_targets` still probes it. No role update can close the gap, so no container plan can be approved.

## Current repo state
- `_container_scope_policy` star reads: `ec2:Describe*`, `logs:DescribeLogGroups` (plus add-on reads).
- The container probe list asks for `sts:GetCallerIdentity` on `*`.

## Research / references used
- Hosted artifact ecd1210c (deploy-on-push push 3, go-app, eu-west-1): preflight `PERMISSION_GAP`, missing `sts:GetCallerIdentity` `*` implicitDeny, `missing_role_actions` empty.
- AWS STS: GetCallerIdentity needs no permission and succeeds even when a policy explicitly denies it.

## Work planned for the PR
- Drop the probe.
- New offline test: every probe of every valid container add-on combination is allowed by its session.

## Acceptance criteria
- The offline evaluation finds no gap for any valid combination.

## Acceptance status
Met locally; hosted re-check on the next container deploy.

## Tests / validation performed
- tests/test_container_session_covers_probes.py: 22 combinations; before the fix all 22 failed on exactly this action.
- Full suite: 3740 passed. make lint passed.

## Evidence files produced
- None.

## Boundaries
- The session policy is unchanged; only the probe list changes.

## Follow-up work
- Re-run the permission check for the waiting push and deploy it.
