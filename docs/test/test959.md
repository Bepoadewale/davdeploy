# test959 — backend Release 6

Date: 2026-12-30
Execution type: Hosted GitHub Actions; no local test suite
Customer repository: none
Commit: 54bd4661 (rebased candidate on main)
AWS account: read-only billing and cost-allocation queries; identifier omitted
AWS region: none for account-level billing; regional tag inventory was read-only

## Resources created

- None. No customer workload, AWS resource or billing configuration was changed.

## Commands executed

- No local test suite was run.
- Hosted run [52652266906](https://github.com/Bepoadewale/davdeploy/actions/runs/52652266906) reached the quota contracts: 79 passed and 2 failed. One SQLite contract exposed timestamp precision at the subscription usage-window boundary; admission records now use the service's UTC timestamp. The PostgreSQL contract verified the concurrent claim, but its cleanup omitted audit rows; cleanup now removes those test-owned rows before their organization.
- Read-only AWS cost-allocation and tag queries found no representative live workload with charges traceable to a named estimate and billing period. The `pilot` tag currently covers budget, DynamoDB and S3 resources only; this is not sufficient evidence for B13.
- Hosted draft-contract run [52663812134](https://github.com/Bepoadewale/davdeploy/actions/runs/52663812134) passed after rebasing: Release 6 quota/idempotency/expiry contracts, PostgreSQL concurrent-admission contracts, lint/complexity, representative blueprint validation and OpenAPI checks.
- Standard CI run [52665189792](https://github.com/Bepoadewale/davdeploy/actions/runs/52665189792) reached the current full suite and found 12 stale assertions expecting schema version 44. The merged Release 8 migration advances the current schema to 45; local E2E and Python failures came from those assertions, not from the quota change. The assertions now check version 45; a new standard CI run is pending.

## Observed result

The entitlement implementation and Release 6 targeted contracts passed hosted validation in run 52663812134. Full standard CI run 52665189792 exposed outdated schema-version expectations; those were updated for schema version 45 and require hosted rerun. B13 remains partial because no comparable workload-to-estimate billing evidence exists.

## Teardown

Not applicable; this work created no resources.

## Final boundary

AWS access was read-only. No customer account, workload, cloud resource or billing configuration was changed. Account identifiers and individual billing amounts are not published here. Actual-versus-estimated charges remain unverified.
