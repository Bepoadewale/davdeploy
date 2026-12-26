# ticket844: retain the v18 apply role template key

PR: https://github.com/Bepoadewale/davdeploy/pull/844
Branch: `chore/retain-apply-template-v18`

## Problem / goal
Role profile v19 (#843) changes the customer apply template. Existing stacks use the v18 template key, published after #839. Published keys are immutable and must stay hosted, so the template host has to retain v18's key before v19 is published.

## Current repo state
- `retained_template_keys` ends with the v17-era apply key (05974b90…) and discovery key (4cd05ee3…).

## Research / references used
- The live apply template URL: `customer-nova-apply-role-60d97b2c…`.

## Work planned for the PR
- Add `cloudformation/customer-nova-apply-role-60d97b2c….yaml` to `retained_template_keys`.

## Acceptance criteria
- The template-host plan adds only the new v19 key, with nothing changed or destroyed.

## Acceptance status
Checked when the template is published.

## Tests / validation performed
- `pytest -q`: 3065 passed.
- `terraform-validate`: passed.

## Evidence files produced
None.

## Boundaries
- None.

## Follow-up work
- Publish v19 and update the apply stack.
