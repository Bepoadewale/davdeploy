# ticket916: roll back to the previous healthy deploy

PR: #916
Branch: rollback

## Problem / goal
When a deploy breaks the service, getting back means repackaging the old commit and resetting the old settings by hand. Line of work #2 asks for one-click rollback to the previous healthy revision.

## Current repo state
- A plan request binds the newest packaging run (`source_artifact_run_id`) and the current settings (`app_settings`). `_source_artifact_build` can load a named earlier packaging run.

## Research / references used
- `_bind_source_build`, `_verified_nova_source_artifact(expected_run_id=…)`, and the runner's strict request bindings in `nova_plan_codebuild`.

## Work planned for the PR
- `request_rollback_plan`: find the most recent healthy apply other than the latest (skipping one identical to what runs now). Request a plan pinned to its build and settings, with `rollback_of_apply_run_id`.
- The runner accepts `rollback_of_apply_run_id` as a validated binding. A replan of a rollback keeps its settings.
- `POST /api/v1/projects/{project_id}/rollback` (Idempotency-Key), CLI `rollback`, MCP `rollback`.

## Acceptance criteria
- After a healthy deploy B replaces a healthy deploy A, a rollback plans A's build and settings. After a failed deploy, it plans the last healthy one.
- With nothing earlier, it says so. The same key returns the same request.

## Acceptance status
Met in unit tests.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3391 passed.
- `make lint`, `make openapi-check`: passed.

## Evidence files produced
- `tests/test_rollback.py`, `tests/test_cli_mcp_lifecycle.py::test_a_rollback_is_requested_from_the_cli_and_mcp_with_an_idempotency_key`
- `docs/architecture/operations.md` (Rollback)

## Boundaries
- A secret deleted since the earlier deploy fails the apply. A replan forced by newer permissions plans the current build and settings.

## Follow-up work
- The web button in the live service panel.
