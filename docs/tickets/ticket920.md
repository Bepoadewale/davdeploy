# ticket920: don't plan a serverless function for a repository without index.py

PR: #920
Branch: serverless-needs-index-py

## Problem / goal
Found in the eu-west-1 certification. The planner chose the serverless blueprint for a Flask repository with no root `index.py`, the only entrypoint the serverless build packages. The customer approved the architecture, then packaging failed with only `FAILED`. The build log said "Pinned repository must contain a regular root index.py entrypoint".

## Current repo state
- Repository discovery reads only manifests and never looks for `index.py`, so the planner can't know.

## Research / references used
- `scripts/customer-serverless-artifact-build.py` `_source_files`.
- CodeBuild log of the failed packaging run.

## Work planned for the PR
- Discovery checks whether `index.py` exists. It never keeps the file's text, because discovery reads no source code. A missing `index.py` adds the deployment hint "no root index.py handler".
- The planner rejects serverless for that hint, with a reason the customer sees. Analyses from before this change carry no hint, so they're unaffected.

## Acceptance criteria
- A repository without `index.py` is not planned serverless, and the rejection says why.
- `index.py` text is never stored.

## Acceptance status
Met in unit tests.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3395 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_planner_decisions.py::test_a_repository_without_index_py_is_not_planned_serverless`
- `tests/test_integration_contracts.py::test_discovery_notes_a_missing_index_py_and_never_keeps_its_source`

## Boundaries
- None.

## Follow-up work
- A failed packaging run should show the build's reason, not just `FAILED`.
