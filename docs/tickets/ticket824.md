# ticket824: a duplicate project name is a 409 conflict, not a 500

PR: https://github.com/Bepoadewale/davdeploy/pull/824
Branch: `fix/duplicate-project-name-409`

## Problem / goal
Creating a project with a name already used in the workspace raised the
database's `uq_project_org_name` IntegrityError, so the API returned 500. A
customer retrying setup saw a server error instead of being told the name is taken.

## Current repo state
- `ProductService.create_project` flushes without handling the unique constraint.
- `translate` maps `ValueError` to 409.

## Research / references used
Found during live testing of the static website cycle: `POST /api/v1/projects` returned 500 for an existing name.

## Work planned for the PR
Catch the IntegrityError at flush, roll back, and raise `ValueError("a project with this name already exists in this workspace")`, which the route returns as 409.

## Acceptance criteria
A duplicate name raises the conflict, and the session stays usable for the next create.

## Acceptance status
Met.

## Tests / validation performed
- `test_a_duplicate_project_name_is_a_conflict_not_a_server_error`.
- Full suite: 2942 passed.
- Lint and pyright.

## Evidence files produced
None.

## Boundaries
No schema change.

## Follow-up work
None.
