# ticket1037: let AI apps and the CLI act for a signed-in person

PR: #1037
Branch: agent-access

## Problem / goal
The owner wants customers to use DavDeploy from the browser, the CLI and their own agents. Only the browser is ready: the CLI takes a password in the terminal and keeps its session only on a Mac, and the MCP server must be installed from the full backend package.

## Current repo state
- API Gateway accepts only Cognito tokens. There is no way to approve, limit or disconnect an app.

## Research / references used
- MCP specification 2026-07-28: authorization, security considerations, Streamable HTTP, versioning. Claude's connector authentication guide.

## Work planned for the PR
- Sign-in for apps: discovery, registration, codes, tokens, revocation, and the website's approval and disconnect APIs.
- The hosted MCP server at `/mcp`, and `/cli/` for the CLI. Gateway routes with their own limits.
- Tables `agent_grants` and `agent_tokens` (schema 47). [ADR-017](../decisions/ADR-017-agent-access.md).

## Acceptance criteria
- No hosted tool approves, takes a secret or removes an account.
- Deploying needs a separate permission that is off by default, and a plan a person approved.
- Disconnecting an app or removing a member ends access at the next call.
- An app that only connects does not wake the database.

## Acceptance status
Met in tests. Hosted checks follow the deploy.

## Tests / validation performed
- The full suite in five parts: 3,978 passed, 1 skipped. `make lint`, pyright and `terraform validate` passed.

## Evidence files produced
- docs/test/test1037.md

## Boundaries
- No customer AWS permission changes. No new AWS service.

## Follow-up work
- The website's approval page and connected apps, the CLI's browser sign-in and package, and hosted checks.
