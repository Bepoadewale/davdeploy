# ticket903: the CLI and MCP drive the whole customer lifecycle

PR: #903
Branch: cli-mcp-lifecycle

## Problem / goal
The CLI and the MCP server only had the older planning, review and dry-run commands. A customer could not take a project from plan to a live deployment, or tear it down, without the web app. Certifying the clients needs each lifecycle step available in both.

## Current repo state
- `cli.py` and `mcp.py` each built their own requests. Neither could create a project, package source, request a Nova plan, preflight, apply, read run status, or manage settings or the spend limit.
- `ProductApiClient` had a 15 second timeout, which is shorter than architecture planning takes. It also sent no idempotency key.

## Research / references used
- The web app's requests: `NewPlanPage.tsx` (project, discovery, intent, plan, customer review) and `DeploymentActions.tsx` (packaging, generated plan runs, apply).
- `docs/product/agent-client-strategy.md`.

## Work planned for the PR
- New `lifecycle_client.py` with one function per lifecycle step. The CLI and MCP both use it.
- CLI commands: `create-project`, `start-plan`, `get-revision`, `decide-revision`, `package-source`, `request-generated-plan [--destroy]`, `replan`, `lifecycle-status`, `preflight-generated-plan`, `apply-generated-plan`, `retry-apply-dispatch`, `get-settings`, `set-variables`, `set-secret` (value on standard input), `delete-secret`, `get-spend-limit` and `set-spend-limit`.
- MCP tools for the same steps, except two. There is no exact-plan approval tool, and no tool that takes a secret's value.
- The MCP server uses the CLI's signed-in session when `DAVDEPLOY_TOKEN` is unset.
- An API refusal is printed as a message with exit code 1, not a traceback.
- Idempotency keys for intents and plan requests. The timeout rises to 180 seconds.

## Acceptance criteria
- Each step sends the same request body as the web app.
- A secret is never an argument.
- MCP cannot approve an exact plan or receive a secret.

## Acceptance status
Met in unit tests. Live certification follows the deploy.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3342 passed.
- `make lint`: passed. The two dispatchers were split so neither grew; their baseline entries were renamed.

## Evidence files produced
- `tests/test_cli_mcp_lifecycle.py` (9 tests).

## Boundaries
- Every request goes through the API, which stays the authority. There are no new endpoints.

## Follow-up work
- Run a full lifecycle live through the CLI, then through MCP, and record it in docs/test.
