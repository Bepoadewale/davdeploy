# ticket760: observed-permission contracts for certified Nova workload shapes

PR: https://github.com/Bepoadewale/davdeploy/pull/760
Branch: `feat/nova-observed-permission-contract`

## Problem / goal

IAM simulation (and the #758 preflight) checks the permissions DavDeploy expects a plan to need. Three hosted applies failed on calls nobody listed: API Gateway creating its service-linked role as the caller (#751), stage tagging (#754), and KMS calls by DynamoDB and by the provider itself (#754, #757). For each certified workload shape, the calls a real run makes have to become a checked contract, so a gap fails CI and not a customer's apply.

## Current repo state

- `main` at `0a89cb3` (after #759).

## Research / references used

- CloudTrail records from hosted sessions 834c4d4c, 548f49ea and e23c6ec0: event sources and names, and `userIdentity.invokedBy` for service-made calls.

## Work planned for the PR

- `nova_permission_contract`: maps CloudTrail events to the IAM action that authorized them. API Gateway v2 operations map to HTTP verbs, and tag calls to their own actions; Lambda's API-version suffixes are stripped. It collects one apply session's calls (service calls and denials included) and checks a contract against the current role ceiling (including its `NotAction` deny) and session scope.
- `scripts/nova_observed_permissions.py <shape> <session> <start> <end>` writes `contracts/nova-permissions/<shape>.json` from CloudTrail after a certification apply and teardown.
- `tests/test_nova_permission_contract.py` checks every committed contract and pins today's three hosted gaps as a regression contract.

## Acceptance criteria

- [x] Event-mapping tests (API Gateway verbs and tags, Lambda suffixes, KMS, IAM); session filtering with service calls and denials; a call outside the ceiling reported for both layers; file validation; regression coverage of the hosted gaps.
- [ ] PR-head CI passes.
- [ ] The first shape's contract is committed from a successful certification apply and teardown.

## Acceptance status

- Met locally (the tool and checks). The first real contract follows the successful hosted run.

## Tests / validation performed

- `pytest -q` (2,675 passed), `make lint` and `pyright`.

## Evidence files produced

- `docs/tickets/ticket760.md`
- `contracts/nova-permissions/README.md`

## Boundaries

- Action coverage only. Conditions and resources stay with the live IAM-simulation preflight.

## Follow-up work

- Record `dynamodb-http-api` from the hosted certification run.
- Run certification for each advertised shape in an isolated account.
