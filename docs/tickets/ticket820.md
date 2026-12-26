# ticket820: plan static websites however they are worded, without a runtime monitoring charge

PR: https://github.com/Bepoadewale/davdeploy/pull/820
Branch: `fix/planner-static-websites`

## Problem / goal
A customer asked to host a plain HTML calculator site with a 50 USD budget.
The intent model classified it as `static_website`, and the planner had two
problems with that:
- It treated only `static_site` and `static_application` as static, so the
  static hosting candidate was rejected.
- It added 50 USD of Prometheus/Grafana monitoring to every candidate. With
  static hosting's 35 USD upper estimate, that refused any site budgeted under
  85 USD.

## Current repo state
`AwsV1Planner._reject` had an exact set check and a flat 50 USD overhead.

## Research / references used
The live intent `3e241b01`: `workload_type: static_website`.

## Work planned for the PR
- **Workload type.** `is_static_workload` accepts `static` and any
  `static_*` wording (`static website`, `static-web-app`). Words such as
  `statistics_api` stay runtimes.
- **Monitoring overhead.** Static hosting carries no monitoring overhead:
  it has no runtime to monitor. Every other class keeps the 50 USD.

## Acceptance criteria
A 50 USD static site plans as `aws-s3-cloudfront-static` under every wording.
Runtime workloads are unchanged.

## Acceptance status
Met in tests.

## Tests / validation performed
- Full suite: 2895 passed.
- Lint and pyright.

## Evidence files produced
None.

## Boundaries
The intent prompt is unchanged.

## Follow-up work
Live static site packaging, then the static website blueprint.
