# ticket845: let an Express service pass the tenant task role

PR: https://github.com/Bepoadewale/davdeploy/pull/845
Branch: `fix/express-task-role-pass`

## Problem / goal

The hosted worker + cache deploy reached apply and failed after seven minutes. CloudTrail shows `ecs:CreateExpressGatewayService` denied: the apply role was not allowed `iam:PassRole` on the tenant task role (`davdeploy-<suffix>-tasks`). The container ceiling let tenant roles be passed only to `ecs-tasks.amazonaws.com`. An Express gateway service passes its roles as `ecs.amazonaws.com`, which the stack's own ECS roles already allowed. The web service gets a task role only with a worker, so the gap appeared with the worker blueprint. The permission preflight passed because no probe covered that pass.

## Current repo state

- `build_nova_apply_container_policy` had two PassRole statements: one for the stack's ECS roles (both ECS services), and one for tenant roles (ECS tasks only).
- `container_simulation_targets` probed the tenant task role only with `ecs-tasks.amazonaws.com`.

## Research / references used

- CloudTrail `CreateExpressGatewayService` AccessDenied events for the apply session of run da24c1b4-2427-4b10-a899-f3949402b66d.
- `ECS_PASSED_TO_SERVICES`, already used for the Express infrastructure and execution roles.

## Work planned for the PR

- Merge the two PassRole statements. The stack's ECS roles and the tenant roles may be passed only to `ecs-tasks.amazonaws.com` and `ecs.amazonaws.com`. Tenant roles are still created only with the workload boundary, and the policy shrinks to 5,996 bytes.
- Probe the tenant task role's pass to `ecs.amazonaws.com`, so the preflight catches this gap.
- Role profile v20; re-render the customer template.

## Acceptance criteria

- The container ceiling allows passing tenant roles to ECS and ECS tasks only.
- The worker preflight simulates that pass.
- The rendered template matches the builders.

## Acceptance status

Met locally. The hosted re-run follows the template publish.

## Tests / validation performed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 3065 passed.
- `make lint PY=.venv/bin/python` and `.venv/bin/pyright`: clean.

## Evidence files produced

None in the repo. The CloudTrail events are summarized above.

## Boundaries

The task role is still boundary-limited, and the session still names only the tenant's roles. No new service can receive a role.

## Follow-up work

Publish the template, update the customer stack, and re-run the worker + cache deploy.
