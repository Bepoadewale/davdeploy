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

## Current repo and hosted state

- DavDeploy `main`: `7463e9f8ce9ae183dc37032f0124c79c4b83df07`. Required CI,
  same-commit hosted canary, protected Terraform plan/apply and API health
  verification passed for the control-plane release.
- Fitness-backend `main`:
  `06fffb3e6720d87a1ea23ba9fd5d42354be982e3`. Its container app provides
  Cognito sign-in, protected routes, Valkey-backed rate limits and a worker
  command. Its separate Lambda adapter is not the selected path.
- Product project `fitness-backend-hosted-container` exists, but no hosted Nova
  customer plan, apply, or workload resource has been created.
- `apps/api/src/davdeploy/nova_container_blueprint.py` currently rejects a
  worker together with identity. `blueprint_capabilities.py` and
  `generated_plan_container_policy.py` reject or exclude this composition.
  There is no private S3 file-storage resource/binding in the container graph.
- The customer CLI session expired. A new login has accepted the current
  account password and is waiting for fresh authenticator MFA; no authenticated
  workspace inspection has yet occurred.

## Research / references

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

## Work planned

- Add a private S3 uploads bucket and required deterministic bindings to the
  selected container stack; expose only its name to the app and grant the ECS
  task role only the required object operations on that bucket.
- Support a web task with Cognito identity, the existing database/cache
  add-ons, an SQS queue and worker. Keep the worker private and bound to the
  same verified image digest; do not expose it publicly.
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
| The selected fixed composition supports identity, private uploads, database and jobs together. | Not started. |
| S3 and task-role permissions are private and resource-scoped; worker has no public listener. | Not started. |
| Actual-plan validation rejects missing controls, extra addresses, public storage, cross-project bindings and unsupported service combinations. | Not started. |
| Cost evidence covers every material new resource; incomplete pricing remains unapprovable. | Not started. |
| Exact-apply role template, broker/session policy, profile version and teardown inventory cover the new resources. | Not started. |
| Required hosted CI passes on the final PR head. | Not started. |
| One hosted workload reaches approved apply, authenticated write/read, private object operation, async processing, update, controlled failure/recovery, destroy and independent absence verification. | Not started; requires a later authenticated hosted run. |

## Validation record

- Draft bootstrap only. No local tests or customer workload request have been
  run. Full required GitHub CI is the implementation gate for this goal.
- Record exact hosted commands and job/run URLs here as the RC advances. Do not
  claim customer acceptance from CI, compilation, Terraform validation, or a
  control-plane health check.

## Evidence files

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

## Follow-up

After this bounded composition is released, resume the existing
`fitness-backend-hosted-container` project and continue through the first
hosted acceptance gate. Keep cross-account isolation, restore testing and the
broader workload matrix as separate gates.
