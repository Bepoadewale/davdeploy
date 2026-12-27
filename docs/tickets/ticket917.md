# ticket917: alarm on the sum of a service's target groups, not each one

PR: #917
Branch: alarm-across-target-groups

## Problem / goal
Live after v37, the redeployed go-app showed `davdeploy-ops-…-unhealthy-1` in `ALARM` while the service was healthy. ECS Express keeps a standby target group beside the serving one, and the standby never has a healthy task. Each customer would get a false alert email.

## Current repo state
- #913 created `server-errors-N` and `unhealthy-N` per target group. `read_metrics` added average latency across groups.

## Research / references used
- Live alarm states: `server-errors-0/1 OK, unhealthy-0 OK, unhealthy-1 ALARM`.
- CloudWatch metric math alarms (`Metrics` with `FILL(m, 0)`).

## Work planned for the PR
- One `server-errors` alarm and one `unhealthy` alarm per container, each over the sum of all its target groups. The per-group alarms are removed as stale on the next sync.
- `read_metrics` takes the slower group's average latency instead of adding averages.

## Acceptance criteria
- With a serving and a standby group, one healthy task keeps `unhealthy` OK.
- Latency is not summed.

## Acceptance status
Met in unit tests. Live after the deploy and the next sync.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3392 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_operations.py` (serving and standby target groups)

## Boundaries
- None.

## Follow-up work
- None.
