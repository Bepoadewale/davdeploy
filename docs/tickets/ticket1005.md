# ticket1005: make the review name only what DavDeploy deploys

PR: #1005
Branch: review-names-what-is-deployed

## Problem / goal
The live review of the full fitness-backend (test1004) listed "application (App Runner)" and "Prometheus-compatible metrics (Amazon Managed Service for Prometheus)". The service is built on ECS Express Mode, and no blueprint builds Prometheus or Grafana.

## Current repo state
- The planner added a Prometheus and a Grafana component and $20–$50 a month of monitoring to every review.
- The aws-app-runner candidate listed its service as App Runner.

## Research / references used
- No blueprint declares aws_aps_workspace or aws_grafana_workspace; the generator is told to omit them.
- Deployed services are monitored through CloudWatch logs and alarms and the operations view.

## Work planned for the PR
- The review's monitoring is CloudWatch metrics, logs and alarms in the operations view, at $0–$10 a month; the plan's estimate prices them exactly.
- The container candidate lists ECS Express Mode. The profile keeps its identifier, aws-app-runner.

## Acceptance criteria
- A review names no Prometheus, Grafana or App Runner service.

## Acceptance status
Met.

## Tests / validation performed
- 2 updated tests, both failing on main. Full suite: 3796 passed. make lint and the doc check passed.

## Evidence files produced
- None.

## Boundaries
- Review text and the review's monitoring range. Field names are unchanged, so clients keep working. The legacy App Runner execution path is untouched.

## Follow-up work
- None.
