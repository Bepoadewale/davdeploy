# ticket846: retain the v19 apply role template key

PR: https://github.com/Bepoadewale/davdeploy/pull/846
Branch: `chore/retain-apply-template-v19`

## Problem / goal
Role profile v20 (#845) changes the customer apply template. Existing stacks use the v19 template key, published after #843. Published keys are immutable and must stay hosted, so the template host has to retain v19's key before v20 is published.

## Current repo state
- `retained_template_keys` ends with the v18 apply key (60d97b2c…).

## Research / references used
- The live `NOVA_APPLY_ROLE_TEMPLATE_URL` repository variable names key e30465d8….

## Work planned for the PR
- Append `cloudformation/customer-nova-apply-role-e30465d8….yaml` to `retained_template_keys`.

## Acceptance criteria
- The template host plan after merge adds only the v20 key and keeps every retained key.

## Acceptance status
Met when the post-merge publish shows "0 to change, 0 to destroy".

## Tests / validation performed
- `scripts/check_doc_conventions.py` passes. CI validates the Terraform.

## Evidence files produced
None.

## Boundaries
No template content changes.

## Follow-up work
Publish v20 and re-run the worker + cache deploy.
