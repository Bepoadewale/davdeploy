# ticket949: user sign-in for container services

PR: #949
Branch: user-sign-in

## Problem / goal
The planner refused any service that needed its own users to sign in ("cannot build user sign-in yet"). Build it for
the container blueprints, so a web service (with or without its PostgreSQL database and cache) gets a user pool.

## Current repo state
- `capability_gap` refused `identity` for every profile.
- No blueprint, plan check, price, session policy, role ceiling or teardown check knew Cognito.

## Research / references used
- Cognito Lite tier: no charge for the first 10,000 monthly active users, without expiry; Cognito's own email is free
  (50 a day). Threat protection and SMS are charged.
- A user pool's ARN is its generated ID (`userpool/<region>_<id>`); `CreateUserPool` authorizes against `*` and takes
  `aws:RequestTag`; pool and client actions take `aws:ResourceTag` of the pool.
- SignUp and InitiateAuth with a client that has no secret are unauthenticated calls: the app needs no AWS permissions.

## Work planned for the PR
- Blueprint: `aws_cognito_user_pool.users` and `aws_cognito_user_pool_client.web_client`, and the service's
  `COGNITO_USER_POOL_ID`, `COGNITO_CLIENT_ID` and `COGNITO_REGION`.
- Capability rule: sign-in with the web container, its database and cache; not with background jobs (the session
  policy would exceed 2,048 bytes).
- Plan policy: the exact pool and client settings; the environment bound to this plan's own pool and client.
- Ownership: the client is untaggable and bound to its pool in the same plan.
- Pricing: the Lite pool (no SMS, threat protection or custom email) and its client have no direct charge.
- Deploy session (apply scope v25): `CreateUserPool` only with the tenant's tag value, pool and client actions only
  on a pool carrying it, `ListUserPools`. Every tenant-named ARN becomes one pattern to make room.
- Deploy role ceiling (profile v38): a new managed policy, `davdeployNovaApplyIdentity-<connection>`, in the same
  stack; `cognito-idp:*` exempt from the inline ceiling's deny (the container policy would exceed 6,144 bytes).
- Plan role ceiling (profile v12) and plan session: three refresh reads, denied on pools without DavDeploy's tag.
- Teardown: the pool by ID from state, confirmed absent by listing pools.
- The planner's prompt names the add-ons as part of the offer (prompt v11).

## Acceptance criteria
- A plan with sign-in compiles, passes the plan policy with reviews only, is priced, and its sessions fit STS.
- A pool or client outside the blueprint's settings, another tenant's pool, or a foreign pool in state is refused.
- Teardown reports a surviving pool and confirms a deleted one.
- Live: deploy a container with sign-in, sign a test user up through the deployed app, tear down.

## Acceptance status
Met in tests with real Terraform plans; the live certification follows the merge, the deploy and the customer
stack update.

## Tests / validation performed
- `tests/test_container_identity_blueprint.py`: 35 tests on two real plans (web; PostgreSQL with cache).
- Full suite and `make lint`.

## Evidence files produced
- `tests/fixtures/container-identity/`
- `docs/architecture/user-sign-in.md`

## Boundaries
- No hosted sign-in page, OAuth or social sign-in; no sign-in with background jobs.

## Follow-up work
- Sign-in with background jobs, if the worker session can be made smaller.
