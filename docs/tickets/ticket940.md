# ticket940: record failure explanations, buildable plans and the permission check job

PR: #940
Branch: status-failures-buildable-preflight

## Problem / goal
Record #934–#939 and frontend #131–#132, with their live checks, and close the three open items they resolve.

## Current repo state
- The implementation status listed these three as open: failed deploys and packaging that do not say why, unbuildable plans, and the in-request permission check.

## Research / references used
- Live runs in account 654654474502 on 28 December.

## Work planned for the PR
- A new section in `docs/IMPLEMENTATION_STATUS.md`; the resolved open items removed.

## Acceptance criteria
- Each change and its live result is recorded.

## Acceptance status
Met.

## Tests / validation performed
- `.venv/bin/python scripts/check_doc_conventions.py`: passed.

## Evidence files produced
- `docs/IMPLEMENTATION_STATUS.md`

## Boundaries
- Documentation only.

## Follow-up work
- Batch IAM simulations that share a context.
