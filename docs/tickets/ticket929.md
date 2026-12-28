# ticket929: record the browser certification and uniform clients

PR: #929
Branch: browser-certification-record

## Problem / goal
Record the website's full-lifecycle certification, the 30-day sign-in of all three clients, the second account's finished migration, and the browser fixes (frontend #129 and #130).

## Current repo state
- The implementation status listed the browser certification and the second account's migration as open.

## Research / references used
- The browser run's log and screenshots, the apply build log, and ECS service events.
- `main.tf` token lifetimes, `cli_auth._refresh_session`, and the frontend's `functions/api/v1/[[path]].ts` cookie.

## Work planned for the PR
- A 28 December section in the implementation status, and the README's client line.

## Acceptance criteria
- The record matches the run: "Deployed and healthy", `/home` 200, "Torn down", and no service left.

## Acceptance status
Met.

## Tests / validation performed
- `.venv/bin/python scripts/check_doc_conventions.py`: passed.

## Evidence files produced
- `docs/IMPLEMENTATION_STATUS.md`

## Boundaries
- Documentation only.

## Follow-up work
- The section's Open list.
