# ticket808: retain the v11 apply-role template for existing stacks

PR: https://github.com/Bepoadewale/davdeploy/pull/808
Branch: `chore/retain-apply-role-v11-template`

## Problem / goal
Publishing the v12 apply-role template (PR #807) would destroy the v11
template object, which existing stacks and setup links still reference.

## Current repo state
`retained_template_keys` lists every earlier published template, but not v11
(`1db0469c…`).

## Research / references used
`scripts/customer-aws-template-host.sh plan` output for main at b35aa73.

## Work planned for the PR
Add the v11 key to `retained_template_keys`.

## Acceptance criteria
The template-host plan only adds the v12 object (1 to add, 0 to destroy).

## Acceptance status
Met: `Plan: 1 to add, 0 to change, 0 to destroy.`

## Tests / validation performed
The template-host saved plan, run against account 654654474502.

## Evidence files produced
None.

## Boundaries
Only changes the retained-key list.

## Follow-up work
Publish v12 and update the customer stack.
