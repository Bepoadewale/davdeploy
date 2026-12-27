# ticket927: retry safe API calls on gateway timeouts

PR: #927
Branch: retry-transient-api-errors

## Problem / goal
Found in the eu-west-1 certification. When an API request passes API Gateway's 29-second limit (two permission preflights at once in one account, where IAM throttles `SimulatePrincipalPolicy`), its caller gets 503. A customer's CLI or MCP command then failed. Worse, an apply build's own request for its input or credentials timed out and failed the teardown ("approved customer execution role could not be verified (Nova apply API request failed)"), which left resources up until someone retried by hand.

## Current repo state
- `ProductApiClient` and the build's signed client each make one attempt.

## Research / references used
- CloudTrail: `SimulatePrincipalPolicy` `ThrottlingException` during concurrent preflights.
- The API Lambda's `Status: timeout` at 29000 ms, and the two failed teardown builds.

## Work planned for the PR
- The build's input and credential calls retry twice (after 3 s and 8 s) on a timeout or HTTP 502/503/504. Both are safe to repeat for the active build, and a refusal is not retried.
- `ProductApiClient` retries on 502/503/504 for a GET, a request with its Idempotency-Key, or a call marked safe. Permission preflight is marked safe because it's read-only. A plain POST is never repeated.

## Acceptance criteria
- Transient gateway failures recover; refusals and unsafe requests are not repeated.

## Acceptance status
Met in unit tests.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3410 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_nova_apply_clients.py::test_a_timeout_or_gateway_error_is_retried_and_a_refusal_is_not`
- `tests/test_cli_auth.py::test_the_client_retries_a_gateway_error_only_when_the_request_is_safe_to_repeat`

## Boundaries
- None.

## Follow-up work
- Run permission preflight as an asynchronous job, and batch resources that share a simulation, so a large plan never nears the gateway limit.
