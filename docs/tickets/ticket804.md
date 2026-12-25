# ticket804: health credentials skip the apply-role simulations that outlast the client

PR: https://github.com/Bepoadewale/davdeploy/pull/804
Branch: `fix/health-credentials-skip-role-simulation`

## Problem / goal

The second hosted PostgreSQL update applied cleanly, but gate 5 recorded `HEALTH_CREDENTIALS_UNAVAILABLE`. The broker answered 200, yet its health request spent about 27 s in `verify_apply_role`: the full apply-role profile, around 184 throttled IAM simulations. The runner's client gives up after 20 s, and API Gateway allows 30 s. In the first update the same step took 11 s.

## Current repo state

`main` at `9c0e57e` (PR #803).

## Research / references used

- API Gateway access log: `/api/v1/nova-apply/credentials` returned 200 at 17:57:10 UTC.
- CloudTrail: `davdeploy-apply-verify` ran at 17:57:11, and `davdeploy-nova-health-…` was assumed at 17:57:38.
- `SimulatePrincipalPolicy ThrottlingException` appears earlier in the day.

## Work planned for the PR

- `_verify_apply_role_profile` runs the profile check for the apply session only. A gate 5 session cannot exceed its own policy (invoke and read one API), whatever the role allows. Its assumed identity and the API's tenant tag are still confirmed.
- The audit record stores null profile fields for a health session.
- The runner's client timeout goes from 20 s to 28 s, just under the gateway's 30 s.

## Acceptance criteria

- [x] Only the apply session runs the simulations.
- [x] A profile identity mismatch still refuses the apply session.
- [x] The tests fail without the fix.
- [x] Suite, lint and pyright pass.

## Acceptance status

Met locally. A hosted update with a healthy result follows the deploy.

## Tests / validation performed

`pytest`: 2,778 passed.

## Evidence files produced

None.

## Boundaries

Health credential brokerage and the client timeout only.

## Follow-up work

A healthy in-place update, then the verified teardown.
