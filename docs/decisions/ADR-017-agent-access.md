# ADR-017: Agent and CLI access

Status: accepted. Date: 2027-01-02.

## Context

Customers use DavDeploy from a browser, the CLI and their own AI agents. The CLI asked for a password in the terminal and kept its session only on a Mac. The MCP server ran only on a customer's computer, from the full backend package.

## Decision

- DavDeploy is its own small OAuth 2.1 authorization server, inside the existing API. A person signs in on the website as usual and approves each app there.
- The hosted MCP server is `POST /mcp` on the same API Lambda. It keeps no session. It serves MCP 2026-07-28 and the three earlier HTTP versions.
- The CLI gets its own token and reaches the API under `/cli/`, limited to the paths its commands use.
- An app's request runs the API's own route in the same process, as the person. Every tenant, role, policy and approval check is the one the website uses. The app's token is not passed on.

## Permissions

| Permission | Allows | Default |
| --- | --- | --- |
| `davdeploy:read` | See projects, plans, costs, logs and status | Always |
| `davdeploy:plan` | Create projects and plans, change plain settings | On |
| `davdeploy:deploy` | Deploy or tear down a plan a person has already approved | Off |

A person changes an app's permissions on the website at any time. The next call follows the change, the 90 days do not restart, and Activity records it. An app that lacks a permission is told which one, and may ask the person to sign in again. No app, the CLI included, can change permissions.

No hosted tool can approve anything, take a secret's value, connect or remove an AWS account, change deploy on push, or change who receives spend alerts.

## Safeguards

- Codes work once, for five minutes, with PKCE S256. Access tokens last an hour. Refresh tokens change on every use; an old one coming back ends the grant. A grant ends after 90 days.
- Only SHA-256 digests are stored.
- Each call reads the person's current membership and role, so removing a member or disconnecting an app works at once.
- An app named by its own web address is fetched over HTTPS from public addresses only, without redirects, up to 16 KB. Any other app is shown as unverified.
- Each grant may make 60 calls a minute.

## Cost

There is no new service. Discovery, registration, `initialize` and `tools/list` do not open the database, so an app that merely connects cannot wake it. A tool call or a token refresh does.

## Consequences

- API Gateway ends a request at 29 seconds, so a tool starts a job and the agent checks back. There is no live percentage.
- `tools/list` checks only that a token is present and unexpired. The list is public information. Each tool call checks the token fully.
- The stdio server stays for development and is not offered to customers.
