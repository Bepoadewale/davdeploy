# ticket847: accept what AWS reports back when re-planning a worker deploy

PR: https://github.com/Bepoadewale/davdeploy/pull/847
Branch: `fix/container-replan-known-values`

## Problem / goal
After the worker + cache apply failed partway (#845), the next deploy plan started from the stored state and failed closed with `PLAN_POLICY_DENIED`. A re-plan reads the created resources back from AWS, and three checks rejected values AWS fills in:
- The task role reports its separately managed queue grant as `inline_policy`.
- The registered worker task definition gains empty `mountPoints`, `portMappings`, `systemControls` and `volumesFrom`.
- The cache endpoint parameter (a plain `String`) reports `key_id: ""`.

The ECS Express pricing shape depends on the container policy, so pricing was also incomplete. Without this fix, any interrupted worker deploy, and any update of a worker deploy, could not be planned.

## Current repo state
- `ContainerPolicy` required `inline_policy` to be absent or empty, and compared the container definition's keys exactly.
- `_check_ssm_parameters` denied any empty `key_id`.

## Research / references used
- A local replay of the hosted plan run 68bc892c… with its exact input and the stored state (serial 5) on the deployed code. It reproduced the three denials and incomplete pricing.

## Work planned for the PR
- Accept `inline_policy` when it is exactly the plan's own queue grant, by name and document.
- Drop those four container definition fields only when they are empty lists.
- Treat `key_id: ""` as no key for a `String` parameter.

## Acceptance criteria
- Replaying the hosted re-plan yields only review findings and complete pricing.
- Another inline grant, or a non-empty port mapping, is still denied.

## Acceptance status
Met. The replay gives the review findings only, with pricing COMPLETE at 5496–16124 minor units per month.

## Tests / validation performed
- `tests/test_container_cache_blueprint.py`: the worker plan with refreshed values passes; a broader inline grant or an added port mapping is denied.
- Full suite: 3067 passed. `make lint` and `pyright` are clean.

## Evidence files produced
None in the repo.

## Boundaries
SecureString parameters still need a non-empty key reference when one is set. No container field other than these four empty defaults is ignored.

## Follow-up work
Re-run the hosted worker + cache deploy.
