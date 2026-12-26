# ticket834: let container applies authorize security group rules on tagged groups

PR: https://github.com/Bepoadewale/davdeploy/pull/834
Branch: `fix/container-database-ingress`

## Problem / goal
The first hosted `container-postgres-v1` apply failed with `EC2 AuthorizeSecurityGroupIngress 403 UnauthorizedOperation`. The database security group admits PostgreSQL from the service VPC, but the apply role ceiling has no `Authorize*` action. The serverless PostgreSQL blueprint's group has no rules at all. The coming worker blueprint also needs `AuthorizeSecurityGroupEgress` for its HTTPS egress rule.

## Current repo state
`EC2_OWNED_ACTIONS` (inline ceiling) and `EC2_PUBLIC_OWNED_ACTIONS` (container managed policy) have only `Revoke*` for security groups.

## Research / references used
CodeBuild build `davdeploy-nova-saved-plan-apply:6ce4b7cb-…` for apply run aacec728 logged `DavDeploy terraform failure: EC2 AuthorizeSecurityGroupIngress 403 UnauthorizedOperation`. Plan, policy, pricing and approval had passed.

## Work planned for the PR
- The container managed policy allows `ec2:AuthorizeSecurityGroupIngress` and `ec2:AuthorizeSecurityGroupEgress`. Its tag-bound deny now also covers security groups, so a rule is authorized only on a DavDeploy-tagged group. The new rule itself has no tags yet, so it is not named.
- The container + database session's simulation probes both actions on a tagged security group.
- Role profile v16. The customer template is re-rendered, and the v15 template key is retained for the publish.

## Acceptance criteria
- A container + PostgreSQL apply can create its database security group's ingress rule.
- An untagged group cannot be changed.

## Acceptance status
Met in tests. The hosted apply is retried after the template is published and the stack updated.

## Tests / validation performed
- `pytest -q`: 2996 passed.
- `make lint` and `pyright`: passed.
- `aws cloudformation validate-template`: valid. The container managed policy is 4,154 bytes, under IAM's 6,144 limit.

## Evidence files produced
None.

## Boundaries
No change to the session policy shape.

## Follow-up work
Publish the v16 template, update the stack, reconcile the failed apply, then re-plan and apply.
