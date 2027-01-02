# ticket1034: retry release migrations while a paused Aurora resumes

PR: #1034
Branch: retry-migrations-while-aurora-resumes

## Problem / goal
Apply 53261037173 (#1033) updated every Lambda, then failed at the migration step because Aurora was paused.

## Current repo state
- The step retries only when SQLAlchemy wraps the resume error in StatementError. Since #1031 the transaction begins outside SQLAlchemy, so the error arrives as DatabaseResumingException.
- Health checks kept Aurora awake until #1033, which hid this.

## Research / references used
- The log of run 53261037173.

## Work planned for the PR
- Retry on either form of the resume error.

## Acceptance criteria
- A paused database is retried; any other error still stops the step at once.

## Acceptance status
Met in tests. The next apply runs the step again.

## Tests / validation performed
- `pytest tests/test_terraform_workflows.py tests/test_deep_health.py`: passed. The test runs the workflow's own jq rule.

## Evidence files produced
- docs/test/test1034.md

## Boundaries
- Workflow only. #1033 had no schema change, so no migration was missed.

## Follow-up work
- None.
