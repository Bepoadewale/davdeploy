# ticket786: load plan revision lists in small batches so large workspaces stay under the Data API result limit

PR: https://github.com/Bepoadewale/davdeploy/pull/786
Branch: `fix/admin-queue-batched-reads`

## Problem / goal

Signed-in testing of davdeploy.tech found the administrator Overview failing
("We could not load workspace overview", 500). `GET /api/v1/admin/customer-plan-revisions`
(with or without `state`) and `GET /api/v1/admin/pending-approvals` return 500
on every call. The same 500 appears for `GET /api/v1/projects/{id}/customer-plan-revisions?limit=100`
on a project with over 100 revisions; `limit=50` (21 KB of summaries) works.

Both queries select whole `InfrastructurePlanRevision` rows, each carrying its
full plan document, in one statement. The hosted database is reached through
the Aurora Data API, which refuses any single result over 1 MiB. The admin
queue had no limit at all.

## Current repo state

`main` at `9c4399d` (PR #785).

## Research / references used

Hosted probes: `limit` 20 and 50 succeed, 100 fails; all admin queue forms
fail. The queue reads every revision in the workspace, including many
submitted acceptance revisions.

## Work planned for the PR

- `_revisions_with_plans`: select ids first, then load full rows ten per
  query, keeping the id order.
- The admin queue (both routes) uses it and is capped at the newest 200.
- The project revision history uses it for its page; cursor and order are unchanged.

## Acceptance criteria

- [x] The queue keeps newest-first order across batches (5 rows, batch 2 → 3 full-row queries).
- [x] Existing history pagination and queue filtering tests pass unchanged.
- [x] Suite, lint and pyright pass.

## Acceptance status

All criteria met locally; hosted recheck after deploy.

## Tests / validation performed

- `test_review_queue_loads_in_batches_and_keeps_newest_first`.
- `pytest`: 2743 passed; `make lint` and `pyright` pass.

## Evidence files produced

None.

## Boundaries

Read paths only. Response shapes are unchanged; the admin queue now returns at
most the newest 200 revisions.

## Follow-up work

Paginate the admin queue if workspaces exceed 200 open revisions.
