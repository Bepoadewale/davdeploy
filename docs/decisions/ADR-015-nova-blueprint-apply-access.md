# ADR-015: Apply access for Nova blueprint plans

- Status: Proposed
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

Pending the owner's choice between the options. Option 1 with the boundary is recommended: it keeps a per-apply session policy and needs no per-blueprint role change.

## Remaining work for gate 4

- The policy builder for the chosen option, with a size test against the compiled blueprint.
- The boundary in the role template and the compiler.
- Wiring `enable_nova_exact_plan_apply_*` and `nova_apply_role_template_url` in `terraform-plan.yml`.
- Upload the template, then create the `davdeploy-NovaApply-*` stack.
