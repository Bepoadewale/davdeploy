# ticket832: retain the role-profile v14 apply template

PR: https://github.com/Bepoadewale/davdeploy/pull/832
Branch: `chore/retain-apply-template-b91016e`

## Problem / goal
PR #831 changed the customer Nova apply-role template (role profile v15). Publishing it would destroy the immutable v14 object, `customer-nova-apply-role-b91016e0…`, which existing customer stacks and setup links still reference. Terraform refuses that because the object has `prevent_destroy`.

## Current repo state
`retained_template_keys` lists every earlier template except the v14 one.

## Research / references used
`scripts/customer-aws-template-host.sh plan` on main 3bda925 failed with `Instance cannot be destroyed` for that key.

## Work planned for the PR
Append the v14 key to `retained_template_keys`.

## Acceptance criteria
The template-host plan only adds the v15 object and destroys nothing.

## Acceptance status
Checked by the plan run after merge.

## Tests / validation performed
- `scripts/terraform-validate.sh`: valid.

## Evidence files produced
None.

## Boundaries
Publishing and the customer stack update happen outside this PR.

## Follow-up work
Publish v15 and update the customer stacks.
