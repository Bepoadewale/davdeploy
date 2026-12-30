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
- Fitness-backend main is `06fffb3e6720d87a1ea23ba9fd5d42354be982e3`.
- The deterministic container capability check rejects identity with jobs;
  the container blueprint has no private file-storage add-on. Do not spend a
  hosted Nova request until the complete required composition passes static
  and hosted CI gates.
- No customer plan, apply, or workload resource exists yet.

## Scope for this RC

Implement the smallest fixed container composition that supports the selected
workload, including deterministic Terraform resources and bindings, actual-plan
policy, permission-profile and role-template coverage, bounded pricing, and
teardown ownership. The API, web and worker tasks must use the same verified
image digest; only the API task exposes the public endpoint; S3 stays private;
task permissions stay resource-scoped; identity and job paths remain
independently authorized; and unsupported custom-domain combinations continue
to fail closed.

Batch related changes and use one full hosted CI run for the finished RC. After
merge and required release checks, submit one hosted request for the pinned
Fitness-backend commit. Preserve exact-plan cost, policy, permission and
approval checks. Do not apply until the exact customer plan and disposable
resource manifest have been reviewed.

## Not claimed

This file is planning evidence only. It does not establish a valid proposal,
saved plan, customer approval, apply, health result, recovery, or teardown.
