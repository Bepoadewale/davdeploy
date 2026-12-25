# ticket787: the administrator review queue names each plan's project and creation time

PR: https://github.com/Bepoadewale/davdeploy/pull/787
Branch: `fix/admin-queue-project-and-date`

## Problem / goal

Signed-in testing of davdeploy.tech showed every Overview review-queue row as
"Workspace plan · Date unavailable". The frontend reads `project_name` and
`created_at`, which the queue items did not include.

## Current repo state

`main` at `a352953` (PR #786).

## Research / references used

`_admin_plan_queue_item` and `OverviewPage.tsx` in the frontend.

## Work planned for the PR

- Queue items (`/admin/customer-plan-revisions`, `/admin/pending-approvals`) add
  `project_id`, `project_name` and `created_at`. Existing fields are unchanged.

## Acceptance criteria

- [x] Queue items carry the project name and creation time.
- [x] Suite, lint, pyright and the OpenAPI check pass.

## Acceptance status

All criteria met locally; hosted recheck after deploy.

## Tests / validation performed

- `test_administrator_dashboard_and_pending_queue_are_workspace_scoped` asserts the new fields.
- `pytest`: 2743 passed; `make lint`, `pyright` and `make openapi-check` pass.

## Evidence files produced

None.

## Boundaries

Additive response fields on two administrator read routes.

## Follow-up work

None.
