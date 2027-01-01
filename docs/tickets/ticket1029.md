# ticket1029: delete workspaces that have packaged an app

PR: #1029
Branch: delete-packaged-workspaces

## Problem / goal
Confirmed workspace deletions failed with `DELETE_INVENTORY_INCOMPLETE` for every workspace that had created a packaging run. Packaged artifacts were also missing from the deletion inventory.

## Current repo state
- Packaging results are stored at `davdeploy/customer/<connection>/projects/<project>/runs/<run>/result.json`. Deletion accepted only `davdeploy/customer/<connection>/runs/<run>/result.json`.
- Built artifacts are stored under the same project folder and were never listed.

## Research / references used
- Three test workspaces whose deletions failed on 2027-01-01, and their `cloud_execution_runs` rows and S3 objects.

## Work planned for the PR
- Accept a result under the run's own project.
- Remove every object version under each project folder the workspace's own runs name.

## Acceptance criteria
- A workspace with packaging runs can be deleted, and its artifacts are gone.
- A result outside the run's own project still blocks deletion.

## Acceptance status
Met in tests. The live deletions are recorded in docs/test/test1029.md after deploy.

## Tests / validation performed
- `pytest tests`: 3,870 passed, 1 skipped.

## Evidence files produced
- docs/test/test1029.md.

## Boundaries
- No IAM change: the API role can already list and delete versions under these paths.

## Follow-up work
- None.
