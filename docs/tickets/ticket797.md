# ticket797: the health credential broker finds a relational tenant's API statement

PR: https://github.com/Bepoadewale/davdeploy/pull/797
Branch: `fix/health-broker-relational-api-statement`

## Problem / goal

The first full hosted PostgreSQL apply created all 27 resources, but gate 5 recorded `HEALTH_CREDENTIALS_UNAVAILABLE`. The broker's `_require_tenant_api` looked for a statement whose Action is exactly `apigateway:*`. The relational session shares that statement with the tagged network (`["apigateway:*", "ec2:*"]`), so `next()` raised `StopIteration` and the request failed with a 500. The runner's derivation already accepted both forms.

## Current repo state

`main` at `82f1188` (PR #796).

## Research / references used

- `davdeploy-api` log at 15:35:03 UTC: `runner_credentials.py` line 771, `_require_tenant_api`, `StopIteration`.
- Locally, the relational session derives a valid health policy.

## Work planned for the PR

- `blueprint_api_scope_statement` in `nova_apply_access` is now the single lookup of the tenant-tagged API statement. Both the health policy derivation and the broker use it.
- A session without such a statement is a refusal, never a crash.

## Acceptance criteria

- [x] The broker confirms a relational tenant's API and refuses a foreign one.
- [x] A policy with no API statement is refused, not a crash.
- [x] The new test fails without the fix.
- [x] Suite, lint and pyright pass.

## Acceptance status

Met locally. The hosted health gate follows the deploy.

## Tests / validation performed

`pytest`: 2,767 passed.

## Evidence files produced

None.

## Boundaries

Health credential brokerage only.

## Follow-up work

Complete the PostgreSQL certification cycle.
