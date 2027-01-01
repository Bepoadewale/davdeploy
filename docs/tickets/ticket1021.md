# ticket1021: keep the published 4855696c deploy-role template

PR: #1021
Branch: retain-published-template

## Problem / goal
A template-host plan for #1020's new deploy-role template wanted to destroy `cloudformation/customer-nova-apply-role-4855696c….yaml`, and `prevent_destroy` stopped it. That template was published for #949 but was never added to `retained_template_keys` when the next revision replaced it. A customer stack may still refer to it, so it must stay published.

## Current repo state
- `retained_template_keys` holds every other published apply-role key. Only 4855696c… was missing: every other object under `cloudformation/customer-nova-apply-role-` in the bucket is listed.

## Research / references used
- The `connection-template-host` README and `retained_template_keys` comment: append the formerly-current key before publishing a later revision.

## Work planned for the PR
- Add the 4855696c… key to `retained_template_keys`.

## Acceptance criteria
- The template-host plan publishes #1020's template and destroys nothing.

## Acceptance status
Met after merge. Evidence is in docs/test/test1021.md.

## Tests / validation performed
- Compared the bucket listing with `retained_template_keys`.
- Template-host plan after merge.

## Evidence files produced
- docs/test/test1021.md.

## Boundaries
- No template content changes.

## Follow-up work
- None.
