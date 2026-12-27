# ticket887: page the apply build lookup past 100 builds

PR: #887
Branch: fix/apply-build-lookup-pages

## Problem / goal

Every Nova apply began failing at dispatch with `APPLY_BUILD_OUTCOME_UNCERTAIN`
("CodeBuild build_start outcome requires reconciliation"), in every account.
Before starting a build, the dispatcher looks for an existing build for the run.
It sends `sortOrder` on every `ListBuildsForProject` page, and CodeBuild refuses
`sortOrder` together with `nextToken`. The apply project reached 101 builds,
so the first second page failed every lookup.

## Current repo state

`NovaExactPlanApplyDispatcher.find_build_by_run_id` sets `sortOrder` on every request.

## Research / references used

- CloudTrail: `ListBuildsForProject InvalidInputException: Sort order can't be specified when passing a nextToken.` at each failed dispatch.
- The apply project lists 101 builds. The plan dispatcher sends no `sortOrder` and works with 128.

## Work planned for the PR

- Send `sortOrder` on the first page only.

## Acceptance criteria

- A lookup across two pages finds the build, with no `sortOrder` beside a `nextToken`.

## Acceptance status

Met by test_find_build_by_run_id_pages_past_one_hundred_builds_without_resending_sort_order.
It fails on the old code and passes on the new.

## Tests / validation performed

- `pytest` (3252 passed), `make lint`.

## Evidence files produced

None.

## Boundaries

- Lookup bounds and identity checks are unchanged.

## Follow-up work

- The bounded lookup (10 pages) refuses projects with more than 1,000 builds.
  Bound the search by the run's creation time before the project gets there.
- Retry the three runs that failed at dispatch.
