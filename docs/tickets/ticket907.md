# ticket907: the CLI and MCP send an Idempotency-Key when applying

PR: #907
Branch: cli-apply-idempotency

## Problem / goal
In the live CLI certification, `davdeploy apply-generated-plan` was refused with `422: Idempotency-Key header required`. The API requires the header on four lifecycle requests. The client sent it on three of them (plan, replan, intent), not on apply.

## Current repo state
- `lifecycle_client.apply_artifact` sent no idempotency key.

## Research / references used
- `contracts/openapi-v1.json`: required `Idempotency-Key` on generated-plan-runs, replan, retry and apply.

## Work planned for the PR
- Apply sends a fresh key on each call. The test asserts it.

## Acceptance criteria
- Apply through the CLI reaches the API's checks.

## Acceptance status
Met live: apply run cafadc49-3793-4d3c-a668-58d3076d2dba was queued.

## Tests / validation performed
- `tests/test_cli_mcp_lifecycle.py`: 9 passed. The full suite runs in CI.

## Evidence files produced
- `tests/test_cli_mcp_lifecycle.py::test_apply_sends_the_approved_digest_and_the_snapshot_choice`

## Boundaries
- Client only.

## Follow-up work
- None.
