# ticket799: the apply credential broker accepts the hour-long session it requests

PR: https://github.com/Bepoadewale/davdeploy/pull/799
Branch: `fix/broker-accepts-hour-apply-session`

## Problem / goal

After #798 the broker requests a 3,600 s apply session, but its own identity check still refused any expiry more than 15 m 30 s away. So every apply was refused with `HTTP 403: Customer execution role identity did not match the approved target`.

The unit test hid this: its fake STS returned a fixed 15-minute expiry whatever was requested.

## Current repo state

`main` at `7e7cc41` (PR #798).

## Research / references used

- Apply build for the finishing teardown: `approved customer execution role could not be verified (… HTTP 403: Customer execution role identity did not match the approved target)`.
- `runner_credentials.issue_nova_apply_credentials`.

## Work planned for the PR

- The expiry ceiling is the requested duration plus 30 s, for both the apply session (3,600 s) and the health session (900 s).
- The fake STS now returns exactly the duration the broker asked for. Without the fix, the three broker tests fail with the hosted 403.

## Acceptance criteria

- [x] The broker tests fail without the fix and pass with it.
- [x] Suite, lint and pyright pass.

## Acceptance status

Met locally. The hosted teardown follows the deploy.

## Tests / validation performed

`pytest`: 2,768 passed.

## Evidence files produced

None.

## Boundaries

Apply credential broker only.

## Follow-up work

Finish the teardown, then the PostgreSQL certification cycle.
