# ticket1024: pause builds from a monthly CodeBuild budget

PR: #1024
Branch: budget-action-monthly

## Problem / goal
The release of #1022 (apply run 53165905592) failed when it created the budget action. AWS returned `InvalidParameterException: AWS Budgets Actions don't support daily granularity budget for now.` Everything else in that apply succeeded, and the deep-health gate passed.

## Current repo state
- `davdeploy-codebuild-daily` exists ($5, DAILY) with an 80% email alert. The action failed to create.

## Research / references used
- The CreateBudgetAction error above.

## Work planned for the PR
- Add `davdeploy-codebuild-monthly`, a $60 MONTHLY CodeBuild cost budget, and attach the pause action to it.
- Keep the daily budget for its email alert.
- The daily limit stays the API's 300-minute cap.

## Acceptance criteria
- The apply creates the monthly budget and the action.

## Acceptance status
Met after deploy. Evidence is in docs/test/test1024.md.

## Tests / validation performed
- tests/test_build_capacity.py asserts the action uses the monthly budget.
- The full suite passes.

## Evidence files produced
- docs/test/test1024.md.

## Boundaries
- No change to the API's limits.

## Follow-up work
- None.
