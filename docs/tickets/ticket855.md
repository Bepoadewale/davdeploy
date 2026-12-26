# ticket855: drop the v22 template key that was never published

PR: https://github.com/Bepoadewale/davdeploy/pull/855
Branch: `chore/drop-empty-template-key`

## Problem / goal
#854 listed the v22 apply-role key (`5583905f…`) in `retained_template_keys` before it was published. The template-host apply then ran from the #854 branch: it uploaded v23 and created the v22 key as an empty object, because a retained key that is not a current source has no content. The `NOVA_APPLY_ROLE_TEMPLATE_URL` variable briefly pointed at that empty object, so the #853 deploy's setup links did too. No stack ever used v22: its change set failed with "Parameter values specified for a template which does not require them".

## Current repo state
`retained_template_keys` names `customer-nova-apply-role-5583905f15cef43a1ad342fabc98a3f5d042edc851a918b8476f3b41540fd864.yaml`, and that object is 0 bytes.

## Research / references used
- `s3api list-objects-v2`: the key's size is 0. `cloudformation validate-template`: "At least one Resources member must be defined".
- `connection-template-host/main.tf`: `source = lookup(current_template_sources, key, null)`.

## Work planned for the PR
Remove the key, so the template-host apply deletes the empty object. The variable now names v23 (`419206b2…`), which is main's template.

## Acceptance criteria
- No retained key serves an empty template.

## Acceptance status
Met after the template-host apply.

## Tests / validation performed
`scripts/terraform-validate.sh`.

## Evidence files produced
None.

## Boundaries
Only the never-used empty object is removed. Published keys with content stay.

## Follow-up work
None. The local publish script now refuses to run from anything but a clean, current main, and refuses to create any object other than the current templates.
