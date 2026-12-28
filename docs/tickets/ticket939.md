# ticket939: say only what no blueprint builds when nothing can be planned

PR: #939
Branch: planner-gap-message

## Problem / goal
Live, after #937, a request that needs user sign-in was refused at planning, correctly. But the message also listed each candidate's other reasons ("CPU self-hosting is not the simplest permitted AI runtime", "Kubernetes-specific capability is not required"). The one that mattered was buried.

## Current repo state
- `plan()` joined every rejected reason of every candidate.

## Research / references used
- Live `start-plan` response (409) for a sign-in request.

## Work planned for the PR
- When every candidate is blocked by its blueprint, the message names only what no blueprint builds.

## Acceptance criteria
- The sign-in refusal names user sign-in and nothing unrelated.

## Acceptance status
Met in tests.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3457 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_blueprint_capabilities.py`

## Boundaries
- None.

## Follow-up work
- None.
