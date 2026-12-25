# ticket775: apply scope v9 lets Terraform see a deleted event source mapping as gone

PR: https://github.com/Bepoadewale/davdeploy/pull/775
Branch: `fix/apply-session-deleted-mapping-get`

## Problem / goal

The gate 6 destroy apply ran Terraform (after #774) and failed with `Lambda GetEventSourceMapping 403 AccessDeniedException`. Terraform deletes the SQS mapping and then polls it until it is gone. The mapping, DynamoDB table and HTTP API were deleted; the function and the resources that depend on it were not, so the teardown is partial.

## Current repo state

- `main` after #774. Apply scope v8, role profile v8.

## Research / references used

Live probe with a temporary role (`nova-stage-probe-tmp`, deleted afterwards), calling `GetEventSourceMapping` on the deleted mapping `9d1d73d1…`:

- Allowed only on `event-source-mapping:*`: `AccessDeniedException … on resource: *`. Lambda authorizes a get of a mapping that no longer exists against `*`.
- Allowed on `*`, with the session's regional Deny exempting the get: `ResourceNotFoundException`, which Terraform's wait expects.

The role ceiling already allows Lambda's actions on `*`. Only the session's regional Deny refused it.

## Work planned for the PR

- Add `lambda:GetEventSourceMapping` to the regional Deny's `NotAction`, next to the mapping create. The session's `*` allow still binds it by `lambda:FunctionArn` (IfExists), and the get is read-only.
- The verifier simulates the get on `*` with the function-prefix context.
- Apply scope `nova-apply-plan-scope.v9` (the plan request binds it); the role profile is unchanged.

## Acceptance criteria

- [x] The session policy fits 2,048 bytes in the longest region name; tests pin the exemption list and the `*` simulation targets.
- [ ] PR-head CI passes.
- [ ] Hosted gate 6: a fresh destroy plan removes the remaining resources and teardown verifies.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,725 passed), `make lint` and `pyright`.

## Evidence files produced

- `docs/tickets/ticket775.md`

## Boundaries

- One read-only action. Existing mappings are authorized against their own ARN with `lambda:FunctionArn`, so other tenants' mappings stay out of reach.

## Follow-up work

- Hosted gate 6, then record the teardown calls in the permission contract.
