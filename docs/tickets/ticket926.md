# ticket926: run permission preflight simulations concurrently

PR: #926
Branch: concurrent-preflight

## Problem / goal
Found in the eu-west-1 certification. Permission preflight runs one IAM `SimulatePrincipalPolicy` per resource, one after another, inside a synchronous API request. Live preflights took 11 to 28 seconds, and API Gateway allows 29. Two preflights at once took longer than that: the API Lambda timed out at 29 seconds, and both callers got HTTP 503.

## Current repo state
- `_simulate_plan_permissions` loops over resources serially.

## Research / references used
- Live preflight durations from the certification logs: up to 28 seconds.
- API Lambda: two `Status: timeout` at 29000 ms on one warm instance, at the same moment as two preflights.

## Work planned for the PR
- Simulate up to six resources at once with a thread pool, and combine the results in sorted resource order, as before.

## Acceptance criteria
- The result is the same as the serial run, and simulations overlap.

## Acceptance status
Met in unit tests. Live preflight times follow the deploy.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3408 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_nova_apply_role_profile.py::test_preflight_simulations_run_at_once_and_report_in_resource_order`

## Boundaries
- Six workers stay well under IAM's request rate.

## Follow-up work
- If plans grow further, run preflight as an asynchronous job.
