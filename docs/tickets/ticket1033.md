# ticket1033: make large workspaces load, and stop health checks waking the database

PR: #1033
Branch: fix-activity-queue-settings

## Problem / goal
On 2027-01-02, in a workspace with 5,903 audit events and 116 submitted plans, Activity returned 500 and the Overview review queue timed out. Health checks kept Aurora awake all day.

## Current repo state
- `/api/v1/audit-evidence` reads every event in one query. The Data API refuses results over 1 MiB with UnsupportedResultException, which the driver does not handle.
- The review queue runs two queries per plan: 13 to 14 s for 116 plans. The browser stops at 15 s.
- Settings sends six requests at once. On a quiet API that started three new instances of 2.4 to 3.2 s each.
- The Route 53 check called `/healthz/deep` every 30 seconds. Aurora has not dropped below 0.5 ACU since 2027-01-01 17:05 UTC.

## Research / references used
- davdeploy-api logs for 2026-12-25 to 2027-01-02: the size error first appears on 2026-12-25, before #1031.
- CloudWatch ServerlessDatabaseCapacity; the Aurora Serverless v2 price of US$0.12 per ACU-hour.

## Work planned for the PR
- Repeat a read that is too large through a server-side cursor, in pages that shrink until each fits. Never repeat a write.
- Add `GET /api/v1/workspace/activity`: newest first, up to 200 events a page.
- Load the review queue's decisions and project names in one query each.
- Add `GET /api/v1/workspace/settings`: the six Settings lists in one request.
- Point the uptime check at `/healthz`, and remove the database from `/healthz/deep`.

## Acceptance criteria
- Every event is returned once. The queue's query count does not grow with each plan's decision or project.
- Visibility rules match the existing lists.
- No health check uses the database, and Aurora pauses when idle.

## Acceptance status
Met in tests and read-only against the hosted database. Live results follow the deploy.

## Tests / validation performed
- `pytest tests`: 3,900 passed, 1 skipped.

## Evidence files produced
- docs/test/test1033.md

## Boundaries
- Two read-only routes are added; no schema or permission changes.
- The owner asked for database checks to be removed. The deploy gate still reads every secret, but no longer detects a database fault.

## Follow-up work
- `/api/v1/audit-evidence` still returns the whole history: 5.0 MB for this workspace, near Lambda's 6 MB response limit. The website no longer uses it.
