# ticket933: record capability parity across the browser, CLI and MCP

PR: #933
Branch: client-capability-parity

## Problem / goal
Record which capabilities each client has, after #931 and #932, and the retirement of the discovery-only connection.

## Current repo state
- The implementation status listed retiring that connection as open.

## Research / references used
- Live CLI and MCP runs against production.

## Work planned for the PR
- A capability table and the live results in the implementation status.

## Acceptance criteria
- The table matches the code; the deliberate MCP gaps are named.

## Acceptance status
Met.

## Tests / validation performed
- `.venv/bin/python scripts/check_doc_conventions.py`: passed.

## Evidence files produced
- `docs/IMPLEMENTATION_STATUS.md`

## Boundaries
- Documentation only.

## Follow-up work
- None.
