# ticket1027: let teardowns run while build spending is paused

PR: #1027
Branch: pause-allows-teardown

## Problem / goal
The Budgets pause policy (#1022) denied StartBuild on every project. The API exempts teardowns from the pause, but IAM would still have refused to start them, so a customer could not remove what they were paying for.

## Current repo state
- Plans, applies and teardowns run on `davdeploy-nova-plan-only` and `davdeploy-nova-saved-plan-apply`.
- `davdeploy-customer-executor` has run only packaging since 1 November 2026.

## Research / references used
- IAM simulation with the live pause policy: explicitDeny on both runners.

## Work planned for the PR
- Exempt the two runners from the deny with NotResource. The API already refuses new plans and applies on them while the policy is attached.

## Acceptance criteria
- With the pause attached, packaging on the executor is denied by IAM, new plans are refused by the API, and neither runner has an explicit deny.

## Acceptance status
Unit tests and simulation pass. The live check follows the deploy.

## Tests / validation performed
- tests/test_build_capacity.py and the full suite.

## Evidence files produced
- docs/test/test1027.md.

## Boundaries
- For plans and applies the pause is enforced by the API, not by IAM.
- Teardowns of the older executor-based lane stay blocked while paused.

## Follow-up work
- None.
