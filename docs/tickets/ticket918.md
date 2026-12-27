# ticket918: a rollback never reaches past a teardown

PR: #918
Branch: rollback-stops-at-teardown

## Problem / goal
Preparing the live rollback test found this. The go-app history is healthy, then torn down, then healthy again. #916 would roll back to the deploy before the teardown, whose settings name a secret deleted at teardown. What ran before a teardown is not the current deployment's past.

## Current repo state
- `request_rollback_plan` skips every non-healthy apply, including `DESTROYED_VERIFIED`.

## Research / references used
- The live history of project 4ea4a0f9-…: `APPLIED_HEALTHY`, `DESTROYED_VERIFIED`, `APPLIED_HEALTHY`.

## Work planned for the PR
- Stop the search at the first teardown.

## Acceptance criteria
- With only a deploy before a teardown, a rollback says there is no earlier healthy deploy.

## Acceptance status
Met in unit tests.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3393 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_rollback.py::test_a_rollback_never_reaches_past_a_teardown`

## Boundaries
- None.

## Follow-up work
- None.
