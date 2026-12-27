# ticket885: one-stack connections do not offer the separate deploy-role link

PR: #885
Branch: fix/one-stack-deploy-role

## Problem / goal

After a one-stack setup (#884) was verified on hosted DavDeploy, the connection
list still reported `apply_role_setup_available: true`. The web app would then
offer "Set up deploy role", although the role already exists. That link creates
a separate stack whose role name, `davdeployNovaApply-<connection>`, collides
with the one-stack role, so the stack would fail.

## Current repo state

`apply_role_setup_available` cannot know whether the role is installed.

## Research / references used

- Hosted check: new connection, `connect` link, one stack in eu-north-1
  (CREATE_COMPLETE), one verify gives VERIFIED and PROFILE_VERIFIED, plus
  `apply_role_setup_available: true`.

## Work planned for the PR

- The connect setup records `connection_mode = byoc_one_stack`. The column is
  existing and free-form, so this needs no schema change.
- For those connections the flag is false, and the deploy-role link is refused.

## Acceptance criteria

- A one-stack connection is never offered, or given, the separate deploy-role link.

## Acceptance status

Met by tests/test_one_stack_connect.py.

## Tests / validation performed

- `pytest` (3250 passed), `make lint`, `make openapi-check`.

## Evidence files produced

None.

## Boundaries

- Existing connections keep `byoc_role_contract` and are unchanged.

## Follow-up work

- The web app says the deploy role is included (frontend #119).
