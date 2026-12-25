# ticket810: retain the rejected v12 apply-role template key

PR: https://github.com/Bepoadewale/davdeploy/pull/810
Branch: `chore/retain-rejected-v12-template`

## Problem / goal
The first v12 apply-role template (`281ccbea…`) was published before IAM
rejected it (fixed in PR #809). Publishing the corrected template would destroy
it, and `prevent_destroy` refuses that.

## Current repo state
`retained_template_keys` ends at v11.

## Research / references used
`scripts/customer-aws-template-host.sh plan` on main at 7ac4a27.

## Work planned for the PR
Retain the rejected key, with a comment, since published keys are immutable.

## Acceptance criteria
The template-host plan only adds the corrected template.

## Acceptance status
Met: `Plan: 1 to add, 0 to change, 0 to destroy.`

## Tests / validation performed
Template-host saved plan against account 654654474502.

## Evidence files produced
None.

## Boundaries
Only changes the retained-key list.

## Follow-up work
Publish the corrected template and update the customer stack.
