# ticket912: discover a new region before its first plan; offer a static website workload

PR: #912
Branch: plan-discovers-region

## Problem / goal
The MCP certification found two gaps:
- `start_plan` in eu-west-1 was refused with "selected cloud connection has no verified inventory for this region". Connecting verifies only us-east-1, so after #908 a customer could not plan in eu-west-1 without a manual discovery call.
- A plain HTML repository was refused with "workload needs a runtime, not static hosting", because no workload choice names static hosting.

## Current repo state
- `_planning_inventory` requires a stored snapshot for the plan's region. `aws-verify` takes a region, and the web app always sends us-east-1.
- The CLI and MCP workload choices were AI API, Web API, Web application, Background worker and Data pipeline.

## Research / references used
- Live: `aws-verify` with `{"region": "eu-west-1"}` for the owner's connection succeeded in 25 seconds (job 2e1b3465-89cb-4910-bc7d-b42df964bb23).
- `planner.hosts_statically` accepts a workload type that starts with "static".

## Work planned for the PR
- `lifecycle_client.ensure_region_inventory`: when the connection has no snapshot of the region, it queues the region's read-only discovery and polls it. `start_plan` calls it first.
- A "Static website" workload choice in the CLI and MCP.

## Acceptance criteria
- The first plan in a new region discovers it, then plans. A failed discovery stops the plan with its error.
- `--workload "Static website"` reaches the intent's constraints.

## Acceptance status
Met in unit tests. Live in the MCP certification.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3365 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_cli_mcp_lifecycle.py::test_the_first_plan_in_a_new_region_discovers_it_first`, `::test_a_failed_region_discovery_stops_the_plan`

## Boundaries
- The web app's new-plan page gets the same behavior in its own PR.

## Follow-up work
- Frontend: discover the region and offer "Static website".
