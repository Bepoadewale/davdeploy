# ticket936: grant packaging log reads through a managed policy

PR: #936
Branch: packaging-logs-managed-policy

## Problem / goal
The control-plane apply for #935 failed: `PutRolePolicy` on `davdeploy-api` returned `LimitExceeded: Maximum policy size of 10240 bytes exceeded for role`. The role's inline policies are at IAM's aggregate limit.

## Current repo state
- #935 added the log grant as an inline policy.

## Research / references used
- `terraform-operations-bootstrap/README.md`: new API grants go in managed policies created there.

## Work planned for the PR
- **Bootstrap:** creates `davdeploy-api-packaging-logs` (`logs:FilterLogEvents` on the three packaging log groups).
- **Control plane:** attaches it, instead of the inline policy.

## Acceptance criteria
- The control-plane apply succeeds, and the API can read only those log groups.

## Acceptance status
The bootstrap was planned and applied from a saved plan: 1 to add, 0 to change, 0 to destroy. The control-plane deploy follows the merge.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: passed.
- `make lint`: passed. `terraform fmt`: clean.

## Evidence files produced
- None.

## Boundaries
- None.

## Follow-up work
- None.
