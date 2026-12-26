# ticket882: new customers get the current connection templates

PR: #882
Branch: fix/current-connection-template

## Problem / goal

The first cross-account connection (account 381491967415) verified discovery,
but its plan role failed: "role allow policy differs from the reviewed profile".
The control plane hands new customers the template named by the
`AWS_CONNECTION_TEMPLATE_URL` environment variable. That variable still named
`customer-discovery-role-4cd05ee3…` from 26 Dec 01:46. Every later read added to
the template (ACM, EC2 instances and launch templates, ECS, EKS, ElastiCache,
ELB) was missing, so every new customer's plan role failed its profile check.
Existing stacks were updated straight from the repo, which hid this.

## Current repo state

The plan workflow required the variable to be set, not current.

## Research / references used

- Verification job error: "role allow policy differs from the reviewed profile".
- The hosted 4cd05ee3 template, diffed against the repo template (sha256
  22e45759…, also hosted), lacks the reads above.
- The environment variables on terraform-plan and terraform-apply were dated
  2026-12-26T01:46Z.

## Work planned for the PR

- Both environment variables now name 22e45759 (set out of band).
- The protected plan refuses to run unless each template URL's key is the sha256
  of the repo template it serves: `customer-discovery-role.yaml`, and
  `customer-nova-apply-role.yaml` when set.
- A workflow test keeps the guard in place.

## Acceptance criteria

- A stale URL fails the protected plan. The current URL passes.

## Acceptance status

Met locally: the guard printed OK for the 22e45759 URL and REFUSED for the 4cd05ee3 URL.

## Tests / validation performed

- `pytest` (3244 passed), `make lint` and the doc conventions check.

## Evidence files produced

None.

## Boundaries

- Customers who installed the stale template update their stack with the current template URL.

## Follow-up work

- Re-verify the cross-account plan role after its stack update.
