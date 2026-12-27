# ticket888: the broker policy allows the Nova health session

PR: #888
Branch: fix/broker-health-session-name

## Problem / goal

In the customer account 381491967415, the serverless Bedrock API applied but was
APPLIED_UNHEALTHY three times. The #886 log named the cause:
`stage=assume-role error=ClientError aws_code=AccessDenied` for the health
session. The broker's identity policy allows AssumeRole on `davdeployNovaApply-*`
only for the session names `davdeploy-apply-verify-*` and
`davdeploy-nova-apply-*`. Gate 5 names its session `davdeploy-nova-health-*`.

In DavDeploy's own account the customer trust alone was enough, because it names
the broker role. Across accounts the caller's policy must allow the call too, so
every IAM-signed health check in a customer account failed.

## Current repo state

`aws_iam_role_policy.api` lists two apply-role session names.

## Research / references used

- API log: `nova apply credentials refused: run=7f3f278f-… purpose=health stage=assume-role error=ClientError aws_code=AccessDenied`.
- The same blueprint is APPLIED_HEALTHY in DavDeploy's account, with signed `/coach` 200.

## Work planned for the PR

- Add `davdeploy-nova-health-*`.
- A test derives every apply-role session name the broker produces and checks it
  against the Terraform policy.

## Acceptance criteria

- Every apply-role session name the broker uses is allowed by its own policy.

## Acceptance status

Met by test_every_apply_role_session_the_broker_names_is_allowed_by_its_own_policy.
It fails without the change.

## Tests / validation performed

- `pytest` (3253 passed), `make lint`, `terraform fmt -check`.

## Evidence files produced

None.

## Boundaries

- The customer trust is unchanged: one broker role and the connection's ExternalId.
- The health session's own policy still allows only invoking and reading the one API.

## Follow-up work

- Rerun the cross-account Bedrock health gate.
