# Nova container composed-workload release candidate

## Goal

Close the first-hosted-workload capability gap on the already selected ECS
container path. The fitness workload needs authenticated API access, private
file storage, database-backed records, and asynchronous jobs in one bounded
customer stack.

## Current evidence

- DavDeploy main is `7463e9f8ce9ae183dc37032f0124c79c4b83df07`; required CI,
  same-commit hosted canary, protected control-plane plan/apply, and `/healthz`
  verification passed.
- Fitness-backend main is `05fa2e356f707203b9242b1e809627c8006d08d7` after PR #3.
  The worker now resolves the RDS-managed database secret from the injected ARN;
  its hosted CI passed.
- The branch now adds the composed identity, PostgreSQL, cache, worker and
  private-upload resource graph, along with exact-plan checks, account-scoped
  apply grants and the matching customer execution-role template. The new
  broker session-policy contract is v27 and customer role profile is v39.
  Final-head hosted CI passed in [run 52812605703](https://github.com/Bepoadewale/davdeploy/actions/runs/52812605703).
  The customer connection profile refresh and hosted workload acceptance are
  still pending.
- No customer plan, apply, or workload resource exists yet.

## Scope for this RC

The composed plan uses fixed Terraform resources and bindings, actual-plan
policy, permission-profile and role-template coverage, bounded pricing, and
teardown ownership. The API, web and worker tasks use the same verified image
digest; only the API task exposes the public endpoint; S3 stays private; task
permissions stay resource-scoped; and unsupported custom-domain combinations
continue to fail closed. The container session-policy grants are explicit and
resource-scoped to stay within AWS STS's 2,048-character limit; its unscoped
entries are provider-required read-only describe/list calls and tagged Cognito
pool creation.

Batch related changes and use one full hosted CI run for the finished RC. After
merge and required release checks, submit one hosted request for the pinned
Fitness-backend commit. Preserve exact-plan cost, policy, permission and
approval checks. Do not apply until the exact customer plan and disposable
resource manifest have been reviewed.

## Working validation state

- No local test suite has been run, per the active goal's hosted-CI workflow.
- `git diff --check` passed for the current worktree.
- Final DavDeploy CI and Fitness-backend PR CI are not yet confirmed
  successful. No AWS customer workload request has been made.

## Not claimed

This file is planning evidence only. It does not establish a valid proposal,
saved plan, customer approval, apply, health result, recovery, or teardown.
