# ticket1017: let the control-plane apply own its managed policies

PR: #1017
Branch: runtime-managed-policies

## Problem / goal
Apply run 53125616220 failed with "LimitExceeded: Maximum policy size": davdeploy-api's six inline policies held 10,133 of IAM's 10,240-byte aggregate limit. The partial apply took the API down for about 11 minutes (#1015). Every new runtime grant so far has had to be a managed policy in this bootstrap root, away from the resources it names. The goal is for the control-plane root to own managed policies for its runtime roles, so the inline policies can shrink.

## Current repo state
- The control-plane apply role (`davdeploy-terraform-apply-github`) may create roles and put inline policies on `davdeploy-*` roles, but it cannot create managed policies.
- Its own inline policies total 9,898 bytes, so the new grant can't go inline there either (it would leave 61 bytes).

## Research / references used
- IAM quotas: 10,240 bytes of inline policy per role in total; 6,144 characters per managed policy; 20 managed policies per role (this account's quota).
- docs/test/test1015.md.

## Work planned for the PR
- A bootstrap managed policy, `davdeploy-terraform-apply-runtime-managed-policies`, attached to the apply role. It allows `iam:CreatePolicy`, `DeletePolicy`, `CreatePolicyVersion`, `DeletePolicyVersion`, `SetDefaultPolicyVersion`, `TagPolicy` and `UntagPolicy` on `policy/davdeploy-runtime-*`. Reads are already covered by ReadOnlyAccess.
- README entry.

## Acceptance criteria
- The bootstrap plan adds exactly the policy and its attachment, changing nothing else.
- It is applied from a reviewed saved plan after merge.

## Acceptance status
The plan is met (2 to add, 0 to change, 0 to destroy). The apply is recorded in docs/test/test1017.md.

## Tests / validation performed
- `terraform fmt`, `terraform validate` and a local `terraform plan -lock=false` of terraform-operations-bootstrap.

## Evidence files produced
- docs/test/test1017.md.

## Boundaries
- No change to the control plane. The next PR moves davdeploy-api's inline grants into `davdeploy-runtime-*` managed policies.

## Follow-up work
- Moving the inline grants, and a plan-time check on the aggregate inline size.
