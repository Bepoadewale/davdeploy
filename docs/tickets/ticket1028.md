# ticket1028: pause builds at US$5 of CodeBuild spend a month

PR: #1028
Branch: codebuild-pause-5-usd

## Problem / goal
The owner wants builds paused automatically at US$5 of CodeBuild spend, not US$60.

## Current repo state
- `monthly_codebuild_budget_usd` defaults to 60. AWS Budgets actions support monthly budgets, not daily ones (#1024).

## Research / references used
- Cost Explorer: CodeBuild cost US$7.76 in December 2026, so a US$5 limit would have paused builds that month.

## Work planned for the PR
- Default `monthly_codebuild_budget_usd` to 5.

## Acceptance criteria
- `davdeploy-codebuild-monthly` has a US$5 limit, and its action stays AUTOMATIC on STANDBY.

## Acceptance status
Met after deploy. Evidence is in docs/test/test1028.md.

## Tests / validation performed
- `pytest tests`: 3,868 passed, 1 skipped.

## Evidence files produced
- docs/test/test1028.md.

## Boundaries
- No change to the daily email budget, the 300-minute daily cap or the pause policy.

## Follow-up work
- None.
