# ticket921: refresh the signed-in token for long MCP sessions

PR: #921
Branch: mcp-token-refresh

## Problem / goal
Found in the eu-west-1 certification. A client that lives longer than one session token, like the MCP stdio server, resolved the token once at startup. After the token expired, every call returned 401 and the agent had to restart the server. Two DavDeploy processes refreshing at the same moment could also lose the Keychain write, and that failed the command even though the new token was valid.

## Current repo state
- `davdeploy-mcp` passed a fixed token to `ProductApiClient`.
- `_refresh_session` raised when the Keychain write failed.

## Research / references used
- Live: two certification runs went from 401 mid-apply, and one hit "Could not store the DavDeploy CLI session in macOS Keychain."

## Work planned for the PR
- `ProductApiClient` accepts a token provider and asks it on every request.
- The MCP server passes the signed-in session's provider. `DAVDEPLOY_TOKEN` stays fixed.
- A refresh whose Keychain write fails still returns its valid token.

## Acceptance criteria
- An MCP server keeps working across token expiry without a restart.
- Concurrent refreshes don't fail a command.

## Acceptance status
Met in unit tests.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3399 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_cli_auth.py` (provider per request; lost Keychain race)
- `tests/test_cli_mcp_lifecycle.py::test_the_mcp_server_uses_the_current_signed_in_token_on_every_call`

## Boundaries
- None.

## Follow-up work
- None.
