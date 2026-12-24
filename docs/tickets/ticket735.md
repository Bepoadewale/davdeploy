# ticket735: scope Nova blueprint applies by tenant prefix, with a workload boundary (ADR-015)

PR: https://github.com/Bepoadewale/davdeploy/pull/735
Branch: `feat/nova-blueprint-apply-scope`

## Problem / goal

Hosted run 5bcdc0cf reached `PLAN_READY_REVIEW_ONLY`, then stopped at `PLANNING_BOUNDARY_BLOCKED`, for two reasons:
- The exact-ARN apply session policy does not support the DynamoDB blueprint's Lambda, IAM, Logs and API Gateway resources. Even where it could, it would be 5,231 bytes, over the 2,048-byte STS limit.
- The planning boundary was hard-coded closed.

Gates 3 (exact-plan approval) and 4 (protected apply) were therefore unreachable.

## Current repo state

- `main` at `c0b3c45`.
- ADR-015 was Proposed.

## Research / references used

- ADR-015 measurement.
- `nova_apply_access.py`, `nova_apply_role_profile.py` and `customer-nova-apply-role.yaml`.
- The compiled plan of run 5bcdc0cf.

## Work planned for the PR

- **Prefix-mode apply scope** (`nova-apply-plan-scope.v3`):
  - It is used only when the caller passes a trusted `BlueprintApplyScope`.
  - The plan runner builds that scope from the ownership scope, never from the plan.
  - Each changed resource must be named inside the tenant prefix or bucket.
- **Role ceiling** (`nova-apply-role-profile.v3`):
  - Adds Logs, Lambda and API Gateway actions.
  - IAM is limited to `role/davdeploy-*`.
  - `CreateRole` and `PutRolePolicy` require the per-connection workload boundary.
  - `PassRole` is allowed only to Lambda.
- **Workload boundary:** a new managed policy in the template, set on the runtime role by the compiler (`BlueprintContext.connection_id`).
- **Template:** rendered from the builders by `scripts/render_customer_nova_apply_role.py`, with a drift test.
- **Simulator:** expands each prefix-mode statement into concrete ceiling actions and probe ARNs, with condition context.
- **Planning boundary:** opens only with tenant-isolated state and a current, hash-consistent apply scope. The manifest writer and persistence share `planning_boundary()`.
- **ADR-015:** marked Accepted.

## Acceptance criteria

- [x] A real local Terraform plan of the recompiled blueprint passes, with Terraform 1.14.7 and the boundary set (executed):
  - plan OK;
  - no policy findings;
  - pricing COMPLETE;
  - apply scope v3 at 1,878 bytes;
  - the role's `permissions_boundary` is the connection's boundary ARN.
- [x] A resource in another tenant's prefix, a foreign bucket, an unrelated function, or an unsupported type is refused.
- [x] `aws cloudformation validate-template` accepts the rendered template.
- [ ] PR-head CI passes.
- [ ] A hosted plan reaches approval (needs infrastructure wiring and the customer stack, which are follow-ups).

## Acceptance status

- Met locally. The hosted gates depend on the follow-up below.

## Tests / validation performed

- `pytest -q` (2,621 passed).
- `make lint`, including the complexity ratchet.
- `pyright`.

## Evidence files produced

- `docs/tickets/ticket735.md`
- `docs/decisions/ADR-015-nova-blueprint-apply-access.md`

## Boundaries

- No infrastructure variables are changed here.
- The apply runner and broker stay disabled until they are wired.

## Follow-up work

- Wire `enable_nova_exact_plan_apply_*` and `nova_apply_role_template_url`.
- Publish the template.
- Create the customer apply-role stack.
- Rerun the hosted request to reach gates 3 and 4.
