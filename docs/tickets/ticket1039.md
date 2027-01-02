# ticket1039: list projects and page activity in the CLI

PR: #1039
Branch: cli-projects

## Problem / goal
A customer who uses only the CLI can find their project ids, and reading activity keeps working in a large workspace.

## Current repo state
- Most commands need a project id, and no command listed them. Agents already had `list_projects`.
- `get-audit-events` returned every event: 4 MB in the first live workspace, with Lambda's limit at 6 MB.

## Research / references used
- The first real sign-in with the published CLI. [ADR-017](../decisions/ADR-017-agent-access.md).

## Work planned for the PR
- `davdeploy projects`, sharing the hosted tool's code.
- `get-audit-events` reads one page of workspace activity. `/cli` allows that read.
- CLI version 1.0.1.

## Acceptance criteria
- `projects` shows ids, and the newest revisions and runs. Activity comes a page at a time.

## Acceptance status
Met in tests. The hosted check follows the release.

## Tests / validation performed
- See docs/test/test1039.md.

## Evidence files produced
- docs/test/test1039.md

## Boundaries
- `GET /api/v1/audit-events` is unchanged. `/cli` gains one read-only route.

## Follow-up work
- Deploy, publish `cli-v1.0.1`, then change the website's install address.
