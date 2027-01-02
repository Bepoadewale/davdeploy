# ticket1036: show progress while the CLI and MCP server wait

PR: #1036
Branch: client-progress

## Problem / goal
The website now shows 0-100% progress on every wait (frontend #158). The CLI and MCP server still wait in silence, up to 10 minutes for a permission check, so a person or an agent cannot tell waiting from stopped.

## Current repo state
- Every CLI command and MCP tool prints nothing until its result.

## Research / references used
- MCP specification, progress: a request's `_meta.progressToken`, rising `progress` values, none after the response.

## Work planned for the PR
- CLI: a bar on stderr in a terminal, a line every 10 seconds otherwise; also for the three waits of `auth login`.
- MCP: `notifications/progress` once a second when the client asks.

## Acceptance criteria
- stdout holds only the result. 100% appears only after success.
- No extra API request.

## Acceptance status
Met in tests.

## Tests / validation performed
- `pytest tests/test_progress.py` and the CLI, MCP and policy tests: 61 passed. `make lint`: passed.

## Evidence files produced
- docs/test/test1036.md

## Boundaries
- The percentage is an estimate from elapsed time. No API, database or infrastructure change, so no deploy is needed.

## Follow-up work
- None.
