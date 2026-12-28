# ticket938: run the permission check as a worker job

PR: #938
Branch: permission-check-job

## Problem / goal
A customer-started permission preflight ran IAM's policy simulations inside one API request, under API Gateway's 29-second limit. Live checks took 11–28 seconds.
- #926 brought the largest plan to about 14 seconds, and #927 retried gateway timeouts.
- Larger plans, or two checks at once in one account (IAM throttles simulations per account), could still pass the limit.
- A retry repeated the whole simulation, and the backend kept simulating after the gateway gave up.

## Current repo state
- `POST …/permission-preflight` ran `run_generated_plan_permission_preflight` synchronously.
- The automatic check when a plan becomes ready already ran in the worker.

## Research / references used
- The account-verification job (`aws-verify`, `run_next_discovery_job`) and the SQS-woken Lambda worker (`lambda_worker.py`, 300-second timeout).

## Work planned for the PR
- **API:**
  - `POST …/permission-preflight` now records a `QUEUED` check, wakes the worker and returns 202 with the status.
  - `GET` on the same path returns the latest check.
  - A check already queued or running for the same scope is returned, not repeated.
- **Worker:** `run_next_permission_preflight` runs it with the same check code, and records the result and audit event.
- **Approval** waits for a running check (`PERMISSION_PREFLIGHT_RUNNING`).
- **Lost checks:** a check left queued or running for 10 minutes reads as unfinished (`UNVERIFIABLE`), so it can be run again. A failed wake-up leaves the check queued. A scope that changed after queueing is not checked.
- **Without a worker queue** (local runs), the check runs before the request returns.
- **CLI and MCP:** `lifecycle_client.preflight` starts the check and polls every 3 seconds, up to 10 minutes.

## Acceptance criteria
- No request waits on IAM's simulations, and the result is the same as before.

## Acceptance status
Met in tests. Live: a CLI preflight after deploy.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3457 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_nova_permission_preflight.py`, `tests/test_cli_mcp_lifecycle.py`, `tests/test_lambda_worker.py`

## Boundaries
- The website polls the same status (frontend change).

## Follow-up work
- Batch simulations that share a context, to lower the number of IAM calls.
