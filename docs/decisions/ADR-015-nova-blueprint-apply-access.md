# ADR-015: Apply access for Nova blueprint plans

- Status: Accepted (option 1, under the owner's blanket approval for the certification goal, 2026-12-24)
- Date: 2026-12-24
- Related: `apps/api/src/davdeploy/nova_apply_access.py`, `infrastructure/cloudformation/customer-nova-apply-role.yaml`

## Context

A protected Nova apply assumes the customer Nova apply role with an STS session policy built from the saved plan (`build_nova_apply_access_policy`). The policy lists every planned resource ARN twice (allow and deny) and must fit the 2,048-byte STS limit. Profiles exist only for the S3 family, SQS and DynamoDB.

The DynamoDB blueprint (`serverless-api-data-async-v1`) compiles to 19 resources:
- S3: a bucket plus five bucket settings.
- DynamoDB: a table.
- SQS: two queues.
- CloudWatch Logs: a log group.
- IAM: a role and an inline policy.
- Lambda: a function, an event-source mapping and a permission.
- API Gateway v2: an API, an integration, a route and a stage.

## Measurement (2026-12-24)

Compiled for project `5c3badc2` in account `654654474502`. Minimal Terraform create, read, update and delete actions were added for Lambda functions and permissions, IAM roles and inline policies, and log groups. API Gateway and the event-source mapping were left out because their ARNs are unknown at plan time.

The exact-ARN policy for 15 of the 19 resources is **5,231 bytes**, 2.6 times the limit. The exact-ARN design cannot carry this blueprint.

## Options

1. **Name-prefix scope:** every blueprint resource is named `davdeploy-<suffix>-*`, where the suffix comes from the project and revision. Allow actions on `…:<type>:davdeploy-<suffix>-*` once per service.
   - API Gateway resources are scoped by a request and resource tag (`davdeploy:project`).
   - The event-source mapping is scoped with the `lambda:FunctionArn` condition.
   - Estimated size: about 1.5 KB.
2. **Managed policies attached to the apply role per blueprint,** with the session policy only narrowing to the prefix. This needs a role template change, not a bigger session policy.

## Security constraint (either option)

The blueprint creates an IAM role and an inline policy (`iam:CreateRole`, `iam:PutRolePolicy`), and passes that role to Lambda (`iam:PassRole`). Without a bound, an apply session could create a role with more access than the apply role itself.

The apply role template should require a permissions boundary:
- `iam:CreateRole` and `iam:PutRolePolicy` are allowed only with the condition `iam:PermissionsBoundary` set to the template's `davdeploy-nova-workload-boundary`.
- `iam:PassRole` is limited to the prefix, with `iam:PassedToService = lambda.amazonaws.com`.
- The compiled `aws_iam_role` sets `permissions_boundary`, which is currently `None` in `nova_apply_role_profile.py`.

## Decision

Option 1 with the workload permissions boundary.

- **Name scope.** The plan runner recomputes the tenant suffix from the trusted ownership scope (`blueprint_name_suffix`, shared with the compiler) and never reads it from the plan. Every changed resource must sit inside `davdeploy-<suffix>-*`, or inside the bucket `davdeploy-<account>-<suffix>`; otherwise no apply scope is issued. API Gateway is scoped by the `DavDeployProject` ownership tag, and event-source mappings by `lambda:FunctionArn`.
- **Size.** Measured on the real compiled plan (20 changes): **1,878 bytes** (version `nova-apply-plan-scope.v3`).
- **Explicit deny.** The deny that guards against resource-policy grants is broad: everything outside this account and region, plus the tenant's IAM role prefix and bucket. Listing each allowed ARN in the deny, as v2 does, would exceed the size limit.
- **Workload boundary.** The role template now holds `davdeployNovaWorkloadBoundary-<ConnectionId>`, covering runtime data actions on `davdeploy-*` resources only.
  - The apply role can create roles, or write inline policies, only on `role/davdeploy-*` and only with that boundary (`iam:PermissionsBoundary`).
  - It can pass a role only to Lambda.
  - It has no `iam:PutRolePermissionsBoundary` or `iam:DeleteRolePermissionsBoundary`.
  - The compiler sets `permissions_boundary` on the runtime role.
- **Template.** The template is rendered from the policy builders (`scripts/render_customer_nova_apply_role.py`), and a test fails if it drifts.
- **Simulator.** Before brokering, the simulator expands each wildcard statement into the role ceiling's concrete actions against a probe ARN, with the condition context (boundary, function ARN, tag).
- **Approval.** The planning boundary opens (`approval_allowed` and `execution_allowed`) only when state is tenant-isolated and the manifest carries a current, hash-consistent apply scope. Approval still also requires `DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY`.

Residual risk:
- The scope allows actions on any `davdeploy-<suffix>-*` name, not only the planned ones. That suffix belongs to this tenant's project and environment in this account, so the reach is that tenant's own resources.

## Remaining work for gate 4

- Done in this change: the policy builder with a size test, the boundary in the role template and the compiler, the simulator, and the approval boundary.
- Wiring `enable_nova_exact_plan_apply_*` and `nova_apply_role_template_url` in `terraform-plan.yml`.
- Upload the template, then create the `davdeploy-NovaApply-*` stack.

The remaining items above are done: the workflow wiring is in place and the deploy role stacks exist.

## Later changes (to 27 December 2026)

- **Managed policies.** Each blueprint family added its own ceiling as a managed policy in the deploy role's stack, once the inline policy reached IAM's 10,240-byte limit: `davdeployNovaApplyContainers-`, `-Vms-`, `-Kubernetes-` and `-Spend-<connection>`. The profile check verifies each one byte for byte.
- **Session-scoped features.** The health gate (`davdeploy-nova-health-*`) and spend alerts (`davdeploy-spend-*`) use the same role through their own session names and session policies.
- **Profile version.** v34 at #898. Every change goes into the one customer stack ([ADR-016](ADR-016-single-customer-stack.md)).
