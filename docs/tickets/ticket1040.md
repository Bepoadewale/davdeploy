# ticket1040: change what a connected app may do

PR: #1040
Branch: agent-permissions

## Problem / goal
A person should be able to give an AI app more or fewer permissions on the website, without connecting it again.

## Current repo state
- Permissions were chosen once, at sign-in. Lowering them meant disconnecting the app.

## Research / references used
- Claude and Claude Code, refused a deploy on the hosted API: both offered to sign in again. Neither can lower a permission.
- [ADR-017](../decisions/ADR-017-agent-access.md).

## Work planned for the PR
- `PUT /api/v1/agent-access/connections/{grant_id}`, and the choices in the list of connected apps.

## Acceptance criteria
- A change applies to the app's next call and is recorded in Activity. The 90 days do not restart.
- Only the person who connected the app can change it, on the website. No app or CLI can.
- The CLI's permission is fixed.

## Acceptance status
Met in tests.

## Tests / validation performed
- See docs/test/test1040.md.

## Evidence files produced
- docs/test/test1040.md

## Boundaries
- No new permission, table or gateway route.

## Follow-up work
- The website's Change permissions button.
