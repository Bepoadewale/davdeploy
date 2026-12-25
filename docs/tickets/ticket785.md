# ticket785: a workspace administrator cannot grant the workspace a subscription

PR: https://github.com/Bepoadewale/davdeploy/pull/785
Branch: `fix/subscription-writes-not-self-service`

## Problem / goal

`PUT /api/v1/billing/subscription` let any workspace administrator set their
own plan name, state (for example `ACTIVE`) and limits, with no payment or
DavDeploy involvement. The limits are not enforced anywhere yet, so this
granted nothing today, but it allowed a workspace to record a paid
subscription it never bought. No UI calls the route.

## Current repo state

`main` at `960256c` (PR #784).

## Research / references used

`set_subscription` and its one test. The limits are read only by
`subscription()`; nothing enforces them.

## Work planned for the PR

- Subscription writes are refused unless the deployment sets
  `DAVDEPLOY_SUBSCRIPTION_WRITES_ENABLED=true` (local fixtures or a future
  billing adapter). Hosted does not set it. Reads are unchanged.

## Acceptance criteria

- [x] Without the setting, an administrator's write is refused and the subscription is unchanged.
- [x] With it, the existing behaviour holds.
- [x] Suite, lint and pyright pass.

## Acceptance status

All criteria met.

## Tests / validation performed

- `test_workspace_administrators_cannot_grant_themselves_a_subscription`.
- The existing subscription test now enables writes explicitly.
- `pytest`: 2742 passed; `make lint` and `pyright` pass.

## Evidence files produced

None.

## Boundaries

No change to subscription reads, the default trial, or any UI.

## Follow-up work

Connect a billing provider that writes subscriptions on payment events.
