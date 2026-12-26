# ticket835: create the container database without Aurora's refused public flag

PR: https://github.com/Bepoadewale/davdeploy/pull/835
Branch: `fix/aurora-cluster-public-flag`

## Problem / goal
The second hosted `container-postgres-v1` apply failed with `RDS CreateDBCluster 400 InvalidParameterCombination`. PR #831 set `publicly_accessible = false` on the Aurora cluster so that the plan would have no unknown value. That flag applies only to Multi-AZ DB clusters, and RDS refuses it for Aurora. AWS provider 6.75.0 marks it computed, so without it the new cluster's value is unknown at plan time and plan policy denied it.

## Current repo state
- The blueprint sets the flag.
- `POLICY_CRITICAL_UNKNOWN_PATHS` refuses an unknown `publicly_accessible` on any `aws_rds_cluster`.
- `_database_public_access_is_safe` already accepts a new Aurora cluster with no flag when every instance is private.

## Research / references used
- Apply build for run 67e2dd64 logged `DavDeploy terraform failure: RDS CreateDBCluster 400 InvalidParameterCombination`.
- Provider v5 plans (the serverless PostgreSQL blueprint's replay) show the flag as a known null. The v6 plan shows `after_unknown.publicly_accessible = true`.

## Work planned for the PR
- Drop the flag from the container blueprint's cluster.
- Allow the unknown flag only for a newly created `aurora-*` cluster whose planned instances are each provably private (`_new_aurora_cluster_instances_are_private`).
- The container database check accepts `None` or `false`.
- Refresh the plan fixture from a new local replay (Terraform 1.14.7, provider 6.75.0).

## Acceptance criteria
- The replayed plan passes policy with reviews only, prices completely, and gets its apply scope.
- A public writer instance still makes the unknown flag a denial.

## Acceptance status
Met in tests and the local replay.

## Tests / validation performed
- `pytest -q`: 2997 passed.
- `make lint` and `pyright`: passed.
- Local plan replay: policy reviews only; pricing COMPLETE 3666–24405; apply scope v13.

## Evidence files produced
Refreshed `tests/fixtures/container-postgres/plan.json` and `proposal.json`.

## Boundaries
No change for existing clusters, whose flag is read back from AWS.

## Follow-up work
Re-plan and apply the hosted deploy.
