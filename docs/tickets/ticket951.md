# ticket951: every hosted plan was refused, because one blueprint flag was not accepted

PR: #951
Branch: fix-trusted-flags

## Problem / goal
From the deploy of #947 and #948 (28 December, 20:15 UTC+1), every hosted plan ended RECONCILIATION_REQUIRED with
"Failed check: unclassified": the deploy-on-push check's second push (go-app) and the two-database certification
(fitness-backend) both failed, in two projects and two blueprints.

## Current repo state
- #947 added `relational_table` to `proposal_blueprint_flags`.
- The control plane splats those flags into `_trusted_apply_access_fields`, which had no `relational_table`
  parameter: each verified result raised `TypeError: unexpected keyword argument`, caught as a reconciliation failure.
- The runner passes the same flags to `BlueprintApplyScope`, which has the field, so it planned normally.

## Research / references used
- Hosted plan runs edbf5657 (go-app, container) and 958b3040 (fitness-backend, serverless): both refused within a
  minute of a successful build.
- Reproduced locally: `_trusted_apply_access_fields(..., **proposal_blueprint_flags(set()))` raises the TypeError.

## Work planned for the PR
- Accept `relational_table` and pass it to the trusted scope.
- A test that every flag `proposal_blueprint_flags` returns is a parameter, and that each blueprint's flags are accepted.

## Acceptance criteria
- A plan result is verified again; the new tests fail without the fix.

## Acceptance status
Met in tests; verified live by re-running the two-database certification after the deploy.

## Tests / validation performed
- `tests/test_trusted_apply_access_flags.py`: 7 passed with the fix, 7 failed without it.
- Full suite and `make lint`.

## Evidence files produced
- None.

## Boundaries
- No change to any policy.

## Follow-up work
- None.
