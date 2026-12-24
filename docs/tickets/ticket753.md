# ticket753: accept a first-apply Terraform state at serial 1 and log fixed-vocabulary apply failures

PR: https://github.com/Bepoadewale/davdeploy/pull/753
Branch: `fix/terraform-state-accepts-first-apply-serial`

## Problem / goal

Hosted apply runs 834c4d4c and 548f49ea created customer resources, but the tenant's state was never saved. The API Gateway access log shows both `POST /api/v1/terraform-state/c88bc9a2…` writes returning **409**, and the state bucket holds no object. So the second run hit `EntityAlreadyExists` and `ResourceAlreadyExists` on the first run's resources.

`TerraformStateStorage.write` required a first state to be serial 0. Terraform persists the empty starting state's first change as **serial 1** (checked with Terraform 1.14.7: a first `apply` of a saved plan writes `serial: 1`). So the first apply of every fresh tenant could never save state.

The runner also hid every Terraform failure behind one fixed message, so this needed CloudTrail and access-log forensics.

## Current repo state

- `main` at `aca3054` (after #752).

## Research / references used

- `/aws/apigateway/davdeploy` access log for apply build 1dbeccf5.
- `list-object-versions` on the state bucket (empty).
- A local Terraform 1.14.7 `terraform_data` apply (`serial 1`).

## Work planned for the PR

- A first state write may be serial 0 or 1. Later writes keep the exact `+1` rule. Lineage checks are unchanged.
- On a failed apply, the runner logs only fixed-vocabulary facts parsed from Terraform's output: AWS service, operation, HTTP status and error code, and Terraform's state-persistence phrases. No ARNs, names or messages are logged.

## Acceptance criteria

- [x] A state test fails without the fix: a first write at serial 1 is accepted, then 2; a first write at 2 is refused.
- [x] A diagnostics test shows only fixed-vocabulary facts survive, with no ARN, account ID or resource name.
- [ ] PR-head CI passes.
- [ ] The next hosted apply persists state.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,645 passed), `make lint` and `pyright`.

## Evidence files produced

- `docs/tickets/ticket753.md`

## Boundaries

- No change to state locking, lineage or credential checks.

## Follow-up work

- Role ceiling and session scope for stage tagging and the DynamoDB managed key, in the next PR.
- Orphaned test resources from the two runs are removed by hand before the next hosted run.
