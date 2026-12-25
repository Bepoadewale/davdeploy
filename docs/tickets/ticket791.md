# ticket791: EC2 request-tag Denies name only the created resource (role profile v10)

PR: https://github.com/Bepoadewale/davdeploy/pull/791
Branch: `fix/ec2-request-tag-deny-scope`

## Problem / goal

The first hosted apply of `serverless-api-postgres-async-v1` (apply run 4785f7e8) created the tagged VPC, then failed: `EC2 CreateSubnet 403 UnauthorizedOperation` and `EC2 CreateSecurityGroup 403 UnauthorizedOperation`.

Those actions also authorize against the parent VPC, and `aws:RequestTag` is not in context for that resource. So the ceiling's `Null aws:RequestTag/DavDeployProject` Deny on `Resource: "*"` matched the VPC. The run is `RECONCILIATION_REQUIRED`.

## Current repo state

`main` at `d06db62` (PR #790).

## Research / references used

- CloudTrail `CreateSubnet` and `CreateSecurityGroup` events: all ownership tags were present in `tagSpecificationSet`, and the VPC carried them.
- The EC2 condition-key applicability per resource type.

## Work planned for the PR

- `ec2:CreateVpc`'s request-tag Deny names `vpc/*`. The subnet and security-group creates' request-tag Deny names `subnet/*` and `security-group/*`. The parent VPC stays bound by its resource-tag Deny.
- Preflight probes the parent VPC with only its resource tag, the context EC2 really gives it.
- Role profile v10, a regenerated template, and the v9 template key retained.

## Acceptance criteria

- [x] `simulate-custom-policy`:
  - the parent VPC (tagged, no request tag) is allowed;
  - an untagged parent VPC is denied;
  - a new subnet without a request tag is denied;
  - `CreateVpc` without a request tag is denied.
- [x] All 183 relational probes are allowed under both policies.
- [x] Suite, lint, pyright, the OpenAPI check and Terraform validate pass.

## Acceptance status

All criteria met. The hosted apply follows the deploy and the stack update.

## Tests / validation performed

- `test_ec2_request_tag_denies_never_cover_the_parent_vpc_of_a_subnet_or_security_group`.
- `pytest`: 2,760 passed.

## Evidence files produced

None.

## Boundaries

- Role ceiling and preflight only.
- Customers update their apply-role stack once (v10).

## Follow-up work

Complete the PostgreSQL apply from the partial state, then the update and the teardown.
