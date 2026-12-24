# ticket763: tested permission contract for the protected control-plane apply role

PR: https://github.com/Bepoadewale/davdeploy/pull/763
Branch: `feat/control-plane-permission-contract`

## Problem / goal

A protected control-plane apply that fails on permissions may already have changed resources. Permission gaps in DavDeploy's own Terraform roles must be caught in CI, before a release reaches the protected apply.

## Current repo state

- `main` at the merge of #762.

## Research / references used

- CloudTrail management events for protected applies `51664862001` and `51667366850` (role `davdeploy-terraform-apply-github`).
- `infrastructure/terraform/terraform-operations-bootstrap/main.tf`: `apply_runtime_config`, `apply_backend`, `apply_control_plane`, plus ReadOnlyAccess.

## Work planned for the PR

- `control_plane_permission_contract.py`: reads the apply role's allowed actions from the bootstrap root, collects one role's observed calls from CloudTrail, and reports every contract call the role doesn't allow. Read verbs count as covered by ReadOnlyAccess. A call authorized by a resource policy needs a reviewed `granted_by` note.
- `scripts/control_plane_observed_permissions.py <run-id>`: merges a successful protected apply's calls into `contracts/control-plane-permissions/serverless-control-plane-apply.json`.
- The contract recorded from two applies: 14 calls. `kms:Encrypt` via Lambda is noted as granted by the `aws/lambda` key policy.
- Tests that run in CI.

## Acceptance criteria

- [x] Every recorded call is allowed (or noted), and the test fails when one isn't.
- [x] Only the apply role's sessions are recorded.
- [ ] PR-head CI passes.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`, `make lint` and `pyright`.

## Evidence files produced

- `contracts/control-plane-permissions/serverless-control-plane-apply.json`
- `docs/tickets/ticket763.md`

## Boundaries

- Read-only against AWS (CloudTrail lookups). No role change.

## Follow-up work

- Record every future protected apply that touches new resource types (a release creating new kinds of resources should be recorded first in a scratch account).
