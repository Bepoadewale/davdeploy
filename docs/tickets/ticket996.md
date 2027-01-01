# ticket996: list every requested add-on in the plan review

PR: #996
Branch: review-lists-add-ons

## Problem / goal
The fitness-backend review (revision c0383359) listed only the app, secrets and monitoring. The plan would also build its PostgreSQL database, cache, sign-in, uploads and job queue, so the customer couldn't see what they were approving.

## Current repo state
- The review's components were the profile's template. Requested add-ons appeared only as catalogued modules.

## Research / references used
- Revision c0383359 content: architecture.components and resource_breakdown.

## Work planned for the PR
- The planner adds one component for each requested add-on. A profile is offered only when its blueprint builds them all.

## Acceptance criteria
- A plan asking for the five add-ons lists Aurora PostgreSQL, Valkey, Cognito, S3 and SQS. A plan without add-ons lists none of them.

## Acceptance status
Met.

## Tests / validation performed
- tests/test_planner_decisions.py: 2 new cases, and the first fails on main. Full suite: 3771 passed. make lint: passed.

## Evidence files produced
- None.

## Boundaries
- The application component's service label is unchanged.

## Follow-up work
- The aws-app-runner profile builds an ECS Express service; its label still says App Runner.
