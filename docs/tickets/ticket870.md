# ticket870: The plan role reads a live VM's launch-template tag

PR: #870
Branch: fix/vm-plan-describe-tags

## Problem / goal

With the VM finally APPLIED_HEALTHY (/healthz 200 through CloudFront), the
teardown plan failed with `TERRAFORM_PLAN_REJECTED`. Refreshing a live
instance, the AWS provider reads its `aws:ec2launchtemplate:id` tag with
`ec2:DescribeTags`. The plan role's ceiling did not allow it. Earlier plans
passed only because no instance existed yet.

## Current repo state

`PLAN_VM_METADATA_ACTIONS` and the discovery template's two VM read lists
lacked `ec2:DescribeTags`.

## Research / references used

- CloudTrail 17:23:04: `davdeployPlan-...` `DescribeTags` filtered on
  `aws:ec2launchtemplate:id` and the instance, with an explicit deny in an
  identity-based policy.
- A local replay of hosted build ababdcc0 with admin credentials and the real
  state: the destroy plan succeeds, which isolates the failure to the role.

## Work planned for the PR

- Add `ec2:DescribeTags` to the VM plan reads and to both discovery template
  lists.
- Plan read v1.13, plan role profile v10. Discovery key 687ac604 is retained.

## Acceptance criteria

- VM teardown plans (and any later plan with a live instance) refresh the
  instance.

## Acceptance status

Pending the hosted teardown after publish.

## Tests / validation performed

- `pytest` (3182 passed), with a regression test.
- `make lint`.

## Evidence files produced

None.

## Boundaries

- A read only, in the VM plan session.

## Follow-up work

- Publish the discovery template and run the VM teardown.
