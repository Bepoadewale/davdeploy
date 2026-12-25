# ticket809: name ec2, ecr and ecs explicitly in the apply-role ceiling deny

PR: https://github.com/Bepoadewale/davdeploy/pull/809
Branch: `fix/apply-role-ceiling-vendor-wildcard`

## Problem / goal
Updating the customer apply-role stack to the v12 template (PR #807) failed. IAM
rejected the inline ceiling: "Action vendors (e.g., aws, ec2, etc.) must not
contain wildcards". The deny's NotAction used `ec*:*` to save bytes.
CloudFormation rolled the stack back to v11.

## Current repo state
The v12 ceiling's final deny exempts `ec*:*`.

## Research / references used
- The CloudFormation stack event for NovaApplyRole.
- IAM Access Analyzer `validate-policy`.

## Work planned for the PR
- List `ec2:*`, `ecr:*` and `ecs:*` instead. The ceiling is 10,208 bytes
  (10,216 at a 40-character connection id), under IAM's 10,240-byte limit.
- Add a test that every action's service prefix is literal and both ceilings
  fit their IAM size limits.

## Acceptance criteria
- The stack update to the corrected v12 template succeeds.
- Tests guard the vendor rule and the sizes.

## Acceptance status
Code and tests done; the stack update follows the merge.

## Tests / validation performed
- Full suite, lint, pyright.
- Access Analyzer validation: the container policy is clean. The inline ceiling
  reports only the `apigateway:TagResource`/`UntagResource` entries, which
  are already in v11 and accepted by IAM.

## Evidence files produced
None.

## Boundaries
No change to what the ceiling allows.

## Follow-up work
Publish the corrected template and update the customer stack.
