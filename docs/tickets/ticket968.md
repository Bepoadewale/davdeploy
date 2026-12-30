# ticket968 — compose the selected Nova container workload

PR: https://github.com/Bepoadewale/davdeploy/pull/968
Branch: `codex/nova-container-composed-rc`

## Problem / goal

The first-hosted Fitness workload is intended to run on the selected ECS
container path. Its workload needs authenticated API routes, private file
storage, database-backed records and asynchronous jobs. The current
deterministic container capability checks reject identity with jobs, and the
container blueprint does not provide private file storage. Submitting a Nova
request before this fixed composition is supported would predictably fail or
produce an incomplete application.

Implement the complete bounded composition in one release candidate and retain
all existing approval, cost, policy, permission, tenant-isolation and teardown
gates.

## Current repo state

- DavDeploy `main`: `7463e9f8ce9ae183dc37032f0124c79c4b83df07`. Required CI,
  same-commit hosted canary, protected Terraform plan/apply and API health
  verification passed for the control-plane release.
- Fitness-backend `main` now includes PR #2 and PR #3 at
  `05fa2e356f707203b9242b1e809627c8006d08d7`. Its container app provides
  Cognito sign-in, protected routes, Valkey-backed rate limits, private uploads,
  durable async jobs, and worker lookup of the RDS-managed secret through its
  injected `DATABASE_SECRET_ARN`. Hosted CI passed for PR #3.
- Product project `fitness-backend-hosted-container` exists, but no hosted Nova
  customer plan, apply, or workload resource has been created.
- The composed capability, compiler, private upload bucket, database-to-worker
  bindings, scoped task grants, actual-plan checks, teardown discovery and
  broker simulation are implemented on this branch; final hosted CI remains
  pending.
- The customer execution-role template now includes a narrowly named SSM read
  grant for the worker's database endpoint and secret ARN parameters. Its role
  profile version is `nova-apply-role-profile.v39`; the broker session-policy
  contract is `nova-apply-plan-scope.v27`. The customer connection stack must
  receive the matching template before the new profile is usable.

## Research / references used

- `AGENTS.md`: one customer connection stack; all new customer permissions go
  through the existing connection templates and profile version; Nova goal
  uses hosted CI, no local test suite, and batches related work in one RC.
- `docs/product/COMPOSED_EXECUTION_GOAL.md` and
  `docs/product/NOVA_CAPABILITY_EVIDENCE_MATRIX.md`: exact-plan workflow and
  required distinction between code, hosted plan, apply, lifecycle and
  customer evidence.
- `apps/api/src/davdeploy/nova_container_blueprint.py`: fixed ECS resources,
  task roles, worker and identity infrastructure.
- `apps/api/src/davdeploy/generated_plan_container_policy.py`: actual-plan
  validation and resource-inventory boundary.
- `apps/api/src/davdeploy/nova_apply_access.py` and
  `docs/architecture/customer-aws-connection.md`: exact apply permissions,
  role-template update and resource-scoped broker policy requirements.
- `apps/api/src/davdeploy/generated_plan_pricing.py` and
  `apps/api/src/davdeploy/nova_teardown.py`: cost evidence and exact owned
  resource absence checks.
- AWS S3 security baseline: block public access, bucket-owner-enforced
  ownership, encryption, and least-privilege object access.

## Work planned for the PR

- Added a private S3 uploads bucket and required deterministic bindings to the
  selected container stack; expose only its name to the app and grant the ECS
  task role only the required object operations on that bucket. (Implementation
  is complete; hosted verification is pending.)
- Added a web task with Cognito identity, the existing database/cache
  add-ons, an SQS queue and worker. Keep the worker private and bound to the
  same verified image digest; do not expose it publicly. (Implementation is
  complete; hosted verification is pending.)
- Extend capability inference, blueprint selection, exact expected inventory,
  actual-plan policy, ownership manifest, cost evidence, IAM broker and
  customer-role template as one contract. Preserve resource and service
  ceilings; bump the role profile version if its permissions change.
- Add the matching hosted CI coverage and update the RC evidence and PR
  verification report with exact commands, hosted run links, outcomes and
  unverified behavior.
- After merge and the protected control-plane release, inspect the current
  workspace/project, perform one hosted Nova request, review its exact priced
  plan and permission preflight, then complete the authorized workload
  lifecycle and independent teardown verification.

## Acceptance criteria

| Criterion | Status |
|---|---|
| The selected fixed composition supports identity, private uploads, database and jobs together. | Implementation and final-head CI pass; hosted plan evidence pending. |
| S3 and task-role permissions are private and resource-scoped; worker has no public listener. | Implementation and final-head CI pass; hosted plan evidence pending. |
| Actual-plan validation rejects missing controls, extra addresses, public storage, cross-project bindings and unsupported service combinations. | Implementation and final-head CI pass; hosted plan evidence pending. |
| Cost evidence covers every material new resource; incomplete pricing remains unapprovable. | Code and CI pass; exact hosted plan pricing evidence pending. |
| Exact-apply role template, broker/session policy, profile version and teardown inventory cover the new resources. | Implementation and final-head CI pass; customer connection profile refresh pending. |
| Required hosted CI passes on the final PR head. | Passed on `bd9b1556` in run [52812605703](https://github.com/Bepoadewale/davdeploy/actions/runs/52812605703). |
| One hosted workload reaches approved apply, authenticated write/read, private object operation, async processing, update, controlled failure/recovery, destroy and independent absence verification. | Pending; no customer workload resources exist yet. |

## Acceptance status

| Criterion | Status |
|---|---|
| The selected fixed composition supports identity, private uploads, database and jobs together. | Implemented; final PR CI pending. |
| S3 and task-role permissions are private and resource-scoped; worker has no public listener. | Implemented; final PR CI pending. |
| Actual-plan validation rejects missing controls, extra addresses, public storage, cross-project bindings and unsupported service combinations. | Implemented; final PR CI pending. |
| Cost evidence covers every material new resource; incomplete pricing remains unapprovable. | Existing S3/SQS pricing gates apply; hosted plan evidence pending. |
| Exact-apply role template, broker/session policy, profile version and teardown inventory cover the new resources. | Implemented; final PR CI and hosted verification pending. |
| Required hosted CI passes on the final PR head. | Pending. |
| One hosted workload completes approved apply, authenticated writes/reads, private object operations, async processing, update, controlled failure/recovery, destroy and independent absence verification. | Pending; requires the later hosted customer run. |

## Tests / validation performed

- No local test suites or customer workload request have been run.
- `git diff --check` — passed.
- `gh pr checks 968 --repo Bepoadewale/davdeploy --watch --interval 120` — all
  final-head checks passed in [run 52812605703](https://github.com/Bepoadewale/davdeploy/actions/runs/52812605703).
- Hosted `make lint && make test && make audit` — passed; hosted
  `make terraform-validate && make kubernetes-render` — passed in the same run.
- CI, compilation, Terraform validation and control-plane health are not
  customer workload acceptance evidence.

## Evidence files produced

- `docs/product/nova-container-composed-rc.md` — RC scope and current evidence.
- `docs/test/test968.md` — to be added before recording a real hosted customer
  workload cycle, if that cycle is executed under this PR.

## Boundaries

- Do not weaken exact-plan, customer approval, cost, policy, least-privilege,
  tenant, state/lock, or ownership checks.
- Do not target DavDeploy control-plane resources with the customer stack.
- Do not run a customer Nova request until static capability preflight and
  hosted CI prove the complete composition is available.
- No customer plan or apply is approved by this documentation PR.

## Follow-up work

After this bounded composition is released, resume the existing
`fitness-backend-hosted-container` project and continue through the first
hosted acceptance gate. Keep cross-account isolation, restore testing and the
broader workload matrix as separate gates.
