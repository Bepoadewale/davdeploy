# ticket997: price DavDeploy's operations alarms in the container estimate

PR: #997
Branch: price-operations-alarms

## Problem / goal
The ECS Express estimate priced the service's two target-tracking alarms. It left out the server-error and no-healthy-task alarms that DavDeploy adds once alert recipients are set.

## Current repo state
- operations.alarm_specs makes two metric-math alarms, each summing one metric per target group.

## Research / references used
- The live eu-west-1 ECS Express service (davdeploy-0da3ccab6a5206ff53d8): two target groups, and only the AlarmHigh and AlarmLow CloudWatch alarms. No persistent rollback alarm.
- CloudWatch bills an alarm per metric it reads.

## Work planned for the PR
- Add a line for 0–4 alarm metrics: zero without recipients, and two alarms × two target groups with them.

## Acceptance criteria
- The ECS Express estimate has the line, with quantity 0–4 and cost 0–40 cents.

## Acceptance status
Met.

## Tests / validation performed
- tests/test_generated_plan_pricing.py pins the line. Full suite: 3769 passed. make lint: passed.

## Evidence files produced
- None.

## Boundaries
- Container services only. Lambda function-error alarms are one metric each, and serverless estimates don't include them yet.

## Follow-up work
- Price the serverless function-error alarms.
