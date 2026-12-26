# ticket849: accept ECS's own role on a created worker service

PR: https://github.com/Bepoadewale/davdeploy/pull/849
Branch: `fix/worker-service-linked-role`

## Problem / goal
The first update of the hosted worker + cache deploy (new image, plus the cache egress from #848) failed closed with `PLAN_POLICY_DENIED`. Once a worker service exists, ECS reports its service-linked role `/aws-service-role/ecs.amazonaws.com/AWSServiceRoleForECS` as `iam_role`, and the worker check allowed only an empty value. No worker deploy could be updated.

## Current repo state
- The worker service check denies any non-empty `iam_role`.

## Research / references used
- A local replay of hosted update plan run e9d1997a… with its exact input and the newest stored state, using `replay_latest.sh` in the session scratchpad.

## Work planned for the PR
- Also accept ECS's own service-linked role, as its path or this account's ARN, for `iam_role`.

## Acceptance criteria
- The replayed update plan has only review findings and complete pricing.
- Any other role on the worker service is denied.

## Acceptance status
Met locally. The replay gives the review findings only, with pricing COMPLETE at 5496–16124.

## Tests / validation performed
- `tests/test_container_cache_blueprint.py`: the refreshed worker plan, now with ECS's role, passes; another role is denied.
- Full suite: 3068 passed. `make lint` and `pyright` are clean.

## Evidence files produced
None.

## Boundaries
The plan still cannot choose a role for the worker service.

## Follow-up work
Re-run the hosted update, then tear down.
