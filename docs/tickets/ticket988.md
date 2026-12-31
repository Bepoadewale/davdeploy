# ticket988: ECS Express and worker vCPU priced 2.4% high

PR: #988
Branch: ecs-cpu-units

## Problem / goal
Release 6 compares an estimate with real AWS charges. The go-app ECS Express service (eu-west-1, running since 28 December) billed, per day, 24 load-balancer hours, 72 public-IPv4 address-hours, 12 Fargate GB-hours and 6.000 vCPU-hours. The estimate matched every line except vCPU: 6.144 vCPU-hours a day. The price lines multiplied ECS CPU units by seconds and labelled the result milli-vCPU-seconds, but ECS has 1,024 units per vCPU, so 256 units (0.25 vCPU) were priced as 0.256 vCPU.

## Current repo state
- The ECS Express web task and the container worker lines used CPU units as millicores. AWS Batch's line converts decimal vCPU to millicores and is correct.

## Research / references used
- Cost Explorer, eu-west-1, 2026-12-29 and 2026-12-30: EU-Fargate-vCPU-Hours:perCPU 6.000 per day, $0.2429.
- Estimate artifact for the service: 663,552,000 milli-vCPU-seconds a month (184.32 vCPU-hours; 180 is correct).

## Work planned for the PR
- `_ecs_cpu_millicores(units)` = units × 1000 / 1024, refusing sizes that are not whole millicores; used by both lines.

## Acceptance criteria
- 256 units price as 250 millicores.

## Acceptance status
Met.

## Tests / validation performed
- The ECS Express pricing test now pins the vCPU quantity; it fails on the old code.
- Full suite: 3740 passed. make lint passed.

## Evidence files produced
- None.

## Boundaries
- Estimates for ECS services and workers fall by 2.4% on the vCPU line; nothing else changes.

## Follow-up work
- The estimate counts the 2 target-tracking alarms; the account also bills ECS Express's rollback alarm and DavDeploy's 2 operations alarms ($0.30 a month).
