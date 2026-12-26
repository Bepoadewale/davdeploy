# ticket864: Let role inspection read the virtual machine ceiling

PR: #864
Branch: fix/vm-policy-inspection

## Problem / goal

The first hosted VM plan was blocked by `PERMISSION_PREFLIGHT_FAILED`
(UNVERIFIABLE: "dedicated customer apply virtual machine policy is
unavailable"). Since #861 the role profile verifies two managed ceilings, but
the inspection session policy let the inspector read only the container one.

## Current repo state

`build_nova_apply_role_inspection_policy` allowed `iam:GetPolicy*` on the
container ceiling's ARN only.

## Research / references used

- Hosted preflight response for project `fitness-backend-vm`.

## Work planned for the PR

- The inspection session reads both ceilings, and nothing else new.

## Acceptance criteria

- Preflight can read and verify both managed ceilings.

## Acceptance status

Met locally.

## Tests / validation performed

- `pytest` (3159 passed), with a new test that the inspection session covers
  both ceilings.
- `make lint`.

## Evidence files produced

None.

## Boundaries

- Read-only IAM policy reads on the stack's own two policies.

## Follow-up work

- Hosted VM deploy.
