# ticket984: price the DynamoDB table beside PostgreSQL

PR: #984
Branch: fix-two-database-pricing

## Problem / goal
A serverless plan with PostgreSQL and a DynamoDB table (#947) could not be approved. The blueprint names the table `items` beside PostgreSQL, but the default DynamoDB usage bounds always named `aws_dynamodb_table.records`. Pricing requires bounds for every planned table exactly once, so it reported `dynamodb_usage_resource_mismatch` and the plan stopped at `COST_EVIDENCE_INCOMPLETE`.

## Current repo state
- `DEFAULT_SERVERLESS_DYNAMODB_USAGE` was keyed by `aws_dynamodb_table.records` for every serverless plan with `nosql_data`.

## Research / references used
- Hosted run fd278133 (eu-west-1, fitness-backend `fixture/serverless-two-databases`): 28 creates, pricing INCOMPLETE, finding `dynamodb_usage_resource_mismatch` on `aws_dynamodb_table.items`.

## Work planned for the PR
- `serverless_table_id(relational)` in nova_blueprints is the one rule for the table's ID.
- `default_dynamodb_usage(relational)` keys the bounds by it; the defaults pass `"relational_data" in required`.

## Acceptance criteria
- For each serverless blueprint with a table, the default bounds name exactly the tables the blueprint compiles.

## Acceptance status
Met locally; hosted re-plan pending deploy.

## Tests / validation performed
- New `test_default_dynamodb_bounds_cover_exactly_the_planned_tables` (2 cases); the PostgreSQL case fails on the old defaults.
- Full suite: 3714 passed, 1 skipped. `make lint` passed.

## Evidence files produced
- None.

## Boundaries
- Usage bounds only; no change to the blueprint's resources or prices.

## Follow-up work
- Re-run the hosted two-database certification after deploy.
