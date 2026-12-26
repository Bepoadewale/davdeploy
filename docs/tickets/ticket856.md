# ticket856: keep the empty v22 template key retained

PR: https://github.com/Bepoadewale/davdeploy/pull/856
Branch: `chore/retain-empty-v22-key`

## Problem / goal
#855 dropped the empty v22 key from `retained_template_keys`, but published template objects have `lifecycle.prevent_destroy`. So the template-host plan now fails, and that would block every future template publish.

## Current repo state
The key is absent from `retained_template_keys`. The object exists (0 bytes) in state.

## Research / references used
- `scripts/customer-aws-template-host.sh plan`: "has lifecycle.prevent_destroy set, but the plan calls for this resource to be destroyed".

## Work planned for the PR
Retain the key again, with a comment like the earlier "published by mistake" key's. No stack or setup link uses it: `NOVA_APPLY_ROLE_TEMPLATE_URL` names v23.

## Acceptance criteria
- The template-host plan has no changes.

## Acceptance status
Met: "No changes. Your infrastructure matches the configuration."

## Tests / validation performed
The template-host plan against the live state.

## Evidence files produced
None.

## Boundaries
Configuration only.

## Follow-up work
None.
