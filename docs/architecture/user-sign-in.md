# User sign-in for container services

A container service can have its own users. When the plan needs user sign-in, the container blueprints
(`container-web-service-v1` and `container-postgres-v1`, with or without the cache) add:

- **A Cognito user pool**, `davdeploy-<tenant>-users`. Users sign up with their email address and verify it through
  Cognito's own email (at most 50 a day). It uses the Lite tier, which has no charge for the first 10,000 monthly active
  users. It has no triggers, custom attributes, custom email sender, SMS, MFA or deletion protection.
- **One app client**, `davdeploy-<tenant>-web`. It has no secret, so the app's own pages can use it. It allows only
  the SRP, password and refresh-token flows, with no OAuth flows, redirects or hosted sign-in page.

The service receives `COGNITO_USER_POOL_ID`, `COGNITO_CLIENT_ID` and `COGNITO_REGION`. None of them is secret.

Sign-in is not offered with background jobs yet: together they exceed the 2,048-byte STS session policy limit.

## Isolation

A user pool's ARN is its generated ID, so it cannot be scoped by name the way the tenant's other resources are.
It is bound by its `DavDeployProject` tag instead:

| Layer | What it allows |
| --- | --- |
| Deploy session | `cognito-idp:CreateUserPool` only with the tenant's tag value; every other pool and client action only on a pool that carries it; `ListUserPools`, which returns names and IDs |
| Deploy role ceiling | The `davdeployNovaApplyIdentity-<connection>` managed policy: the same actions, on any pool created with, or carrying, a `DavDeployProject` tag |
| Plan session | `DescribeUserPool`, `DescribeUserPoolClient` and `GetUserPoolMfaConfig`, denied on any pool without DavDeploy's management tag |
| Plan policy | The exact pool and client settings above, and the service's three settings bound to this plan's own pool and client |
| Teardown | The pool is recorded by ID from state and confirmed absent by listing pools: a deleted pool has no tag to match |

To make room, the container deploy session now names every tenant-named resource (service, repository, log group,
queues, cache, parameter, database) as one pattern, `arn:aws:*:<region>:<account>:*davdeploy-<tenant>*`.

## Customer stack

The deploy role profile is v38 (the new managed policy, and `cognito-idp:*` exempt from the inline ceiling's deny),
and the plan role profile is v12 (the three reads). Existing connections update their one stack; a connection still on
the older profiles keeps every plan it had.
