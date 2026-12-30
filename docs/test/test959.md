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
- A read-only AWS billing and database cross-check mapped a project budget's cost-allocation tag to its saved plan and execution history. The project has one failed execution and two artifact-ready runs, but no successful apply. The project has current-month actual charges, but no completed workload window to reconcile against the full-month estimate; B13 remains partial. No project name, identifier, account ID or individual amount is published here.
- Hosted draft-contract run [52663812134](https://github.com/Bepoadewale/davdeploy/actions/runs/52663812134) passed after rebasing: Release 6 quota/idempotency/expiry contracts, PostgreSQL concurrent-admission contracts, lint/complexity, representative blueprint validation and OpenAPI checks.
- Standard CI run [52665189792](https://github.com/Bepoadewale/davdeploy/actions/runs/52665189792) reached the current full suite and found 12 stale assertions expecting schema version 44. The merged Release 8 migration advances the current schema to 45; local E2E and Python failures came from those assertions, not from the quota change. The assertions now check version 45.
- Full standard CI run [52666167134](https://github.com/Bepoadewale/davdeploy/actions/runs/52666167134) passed all backend jobs on the updated code candidate. This follow-up billing-evidence documentation change requires its own hosted run.

## Observed result

The entitlement implementation and full standard CI passed hosted validation in run 52666167134. Read-only billing review found current project-tagged actual charges, but the linked project has no successful apply to define a comparable workload period. B13 remains partial until a representative applied workload has a traceable estimate and matching billing window.

Backend CI run [52837692036](https://github.com/Bepoadewale/davdeploy/actions/runs/52837692036)
exposed that the new tenant-scoped subscription-admission table was not yet in the Release 4
export/deletion inventory. The allowlist and inventory now include it, and workspace exports
redact its caller-supplied idempotency key.

## Teardown

Not applicable; this work created no resources.

## Final boundary

AWS access was read-only. No customer account, workload, cloud resource or billing configuration was changed. Account identifiers and individual billing amounts are not published here. Actual-versus-estimated charges remain unverified.
