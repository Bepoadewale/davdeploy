# ticket932: connect-account answers with the connection that can plan

PR: #932
Branch: connect-account-prefers-planning

## Problem / goal
Live use of `davdeploy connect-account` (#931) on account 654654474502 correctly created no second connection. But it answered with the first verified connection, `b9e6faf1`, which is discovery-only. The website's New plan was fixed to prefer the connection whose plan role is verified (frontend #129); the CLI and MCP should choose the same way.

## Current repo state
- `connect_account` returned the first VERIFIED connection.

## Research / references used
- Live `davdeploy connections` output.
- `connectionForPlanning` in the frontend.

## Work planned for the PR
- Prefer a verified connection whose plan role is `PROFILE_VERIFIED`.

## Acceptance criteria
- With both kinds of connection, the one that can plan is returned.

## Acceptance status
Met.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_cli_mcp_connections.py::test_an_account_with_two_connections_answers_with_the_one_that_can_plan`

## Boundaries
- None.

## Follow-up work
- None.
