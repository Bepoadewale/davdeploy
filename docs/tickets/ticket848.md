# ticket848: let the worker reach the cache

PR: https://github.com/Bepoadewale/davdeploy/pull/848
Branch: `fix/worker-cache-egress`

## Problem / goal
The hosted worker + cache deploy applied healthy. The web service served `/healthz` with `"cache":"ok"`, and the visits counter worked, but queued jobs were never counted. The worker logged `redis.exceptions.TimeoutError: Timeout connecting to server`. Its security group allows egress only on 443, so it could not reach the cache's ports 6379–6380. The cache accepts those ports from the tenant VPC. A worker that uses the cache could never reach it.

## Current repo state
- `worker-security` has one egress rule: TCP 443 to 0.0.0.0/0.
- `ContainerPolicy` required exactly that rule.

## Research / references used
- `describe-security-groups` on the hosted deployment. The cache group allows ingress on 6379–6380 from 10.206.0.0/16; the worker group allows egress on 443 only.
- The worker's CloudWatch log stream.

## Work planned for the PR
- `worker_egress(cache=...)` in the blueprint adds TCP 6379–6380 to the tenant VPC CIDR only when the cache add-on is present.
- The policy compares the worker group's egress, order-insensitive, with that function.
- Regenerate the worker + cache fixture with the local replay; only the worker group's egress changes.

## Acceptance criteria
- A worker with the cache gets egress to the cache ports inside the VPC only.
- Widening that rule to 0.0.0.0/0 is denied.
- A worker without the cache keeps HTTPS only.

## Acceptance status
Met locally. The hosted update follows the deploy.

## Tests / validation performed
- `tests/test_container_cache_blueprint.py::test_the_worker_reaches_the_cache_only_inside_the_tenant_network`.
- Full suite: 3068 passed. `make lint` and `pyright` are clean.
- Local replay of the worker + cache plan: review findings only, pricing COMPLETE.

## Evidence files produced
- `tests/fixtures/container-cache/worker-plan.json` and `worker-proposal.json`, regenerated.

## Boundaries
The rule stays inside the tenant VPC, and the worker still accepts no ingress.

## Follow-up work
Apply the change to the hosted deployment as an update. Confirm that queued jobs are counted, then tear down.
