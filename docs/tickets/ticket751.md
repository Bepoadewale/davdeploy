# ticket751: allow the API Gateway service-linked role create the HTTP API stage needs

PR: https://github.com/Bepoadewale/davdeploy/pull/751
Branch: `fix/apply-scope-apigateway-service-linked-role`

## Problem / goal

The first hosted `terraform apply` of the DynamoDB blueprint (apply run 834c4d4c, build dc2c6ec2) ran with the customer credentials and created the workload role, the DLQ, the bucket, the log group and the HTTP API. It then failed.

CloudTrail: `apigateway CreateStage AccessDenied` because `iam:CreateServiceLinkedRole` on `role/aws-service-role/ops.apigateway.amazonaws.com/AWSServiceRoleForAPIGateway` was denied explicitly (by the session policy's regional deny). The service-linked role already exists (2026-11-02). API Gateway still needs the caller to hold the permission.

## Current repo state

- `main` at `a5dfe48` (after #750).

## Research / references used

- CloudTrail for the apply session `davdeploy-nova-apply-834c4d4c…`.
- `aws iam get-role --role-name AWSServiceRoleForAPIGateway`.

## Work planned for the PR

- Role ceiling (profile **v4**): allow `iam:CreateServiceLinkedRole` on the exact API Gateway service-linked role ARN, only with `iam:AWSServiceName = ops.apigateway.amazonaws.com`. The customer template is re-rendered.
- Session policy (**v5**): add `…:role/aws-service-role/ops.apigateway*` to the IAM resource list and to the regional deny's exemptions. The deny still doesn't exempt other roles, so no other role can be assumed through a trust policy.
- Merge the two read-only `"*"` allows (`DescribeLogGroups`, `GetCallerIdentity`) into one statement to stay within STS: 1,990 bytes in us-east-1 and 2,045 in ap-southeast-2. All inputs are fixed-length, so this is deterministic.
- The verifier probes the exact service-linked role with its service-name context.

## Acceptance criteria

- [x] Tests pin the ceiling grant and its condition, the session pattern in the allow and the deny exemptions, the exact probe, and the size in two regions. The full suite passes.
- [ ] PR-head CI passes.
- [ ] Template republished, customer stack updated, and the live role verified against v5.
- [ ] A fresh hosted plan, approval and apply completes.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`, `make lint` and `pyright` pass. The template is re-rendered from the builders.

## Evidence files produced

- `docs/tickets/ticket751.md`

## Boundaries

- The apply session can only *create* the API Gateway service-linked role (a no-op when it exists). It cannot delete or modify it, or any other service role.

## Follow-up work

- The health and teardown branch (gates 5 and 6) rebases on this, as scope v6 and profile v5.
