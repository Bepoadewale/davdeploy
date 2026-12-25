# ticket778: the DynamoDB HTTP API contract covers certified teardown (71 observed calls)

PR: https://github.com/Bepoadewale/davdeploy/pull/778
Branch: `feat/dynamodb-http-api-teardown-contract`

## Problem / goal

Gate 6 is certified for the DynamoDB HTTP API blueprint: the hosted destroy plan, permission preflight, approval and protected apply ended `DESTROYED_VERIFIED` (apply run `4a2892ae…`), and every tenant resource was independently confirmed absent. The permission contract recorded only create sessions (#768), so CI did not yet check that the ceiling and scope still allow teardown.

## Current repo state

- `main` after #777. Contract: 58 calls from the two create sessions.

## Research / references used

- Teardown sessions: `davdeploy-nova-apply-0dfb38a8…` (00:38–00:42Z, interrupted; deleted the mapping, table and API) and `davdeploy-nova-apply-4a2892ae…` (01:27–01:30Z, finished it).
- `DeleteBucketOwnershipControls` and `DeleteBucketPublicAccessBlock` are authorized by `s3:PutBucketOwnershipControls` and `s3:PutBucketPublicAccessBlock`. The recorder used the event names, which the contract test reported as gaps.

## Work planned for the PR

- Merge both teardown sessions into `contracts/nova-permissions/dynamodb-http-api.json` (71 calls, four sources).
- Map the two S3 delete events to their IAM actions, with tests.

## Acceptance criteria

- [x] `tests/test_nova_permission_contract.py` passes: the current ceiling (v8) and scope (v9) allow every create and teardown call.
- [x] Mapping tests for the two events.
- [ ] PR-head CI passes.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,729 passed), `make lint` and `pyright`.

## Evidence files produced

- `contracts/nova-permissions/dynamodb-http-api.json`
- `docs/tickets/ticket778.md`

## Boundaries

- Records observed calls only; the IAM policies are unchanged.

## Follow-up work

- Update (gate 2 against a changed revision) for this shape, and certification of the next blueprint shape.
