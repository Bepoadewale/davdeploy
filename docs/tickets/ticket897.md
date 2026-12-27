# ticket897: the role check can read the spend alerts policy

PR: #897
Branch: fix/spend-policy-self-read

## Problem / goal
After #896, the owner account's updated deploy role failed its deploy check as `UNVERIFIABLE`. The check reads every attached managed policy. Its inspection session could read only the container, VM and Kubernetes policies, and the new spend policy gave no read on itself, unlike the other three.

## Current repo state
`build_nova_apply_role_inspection_policy` listed three managed-policy ARNs. `build_nova_apply_spend_policy` had no `iam:GetPolicy`/`iam:GetPolicyVersion` statement.

## Research / references used
Live run sb4 in account 654654474502: `deploy preflight 200 UNVERIFIABLE`, with `role_profile_version` v33 and no missing actions.

## Work planned for the PR
- The spend policy grants the read on itself, matching the other managed ceilings. The template is re-rendered.
- The inspection session policy lists the spend policy.
- The spend session's own policy stays without the read.
- The `80f003aa…` deploy role template is retained, because the owner's stack uses it.

## Acceptance criteria
The inspection may read the spend policy; the template matches the builders; a live deploy check passes.

## Acceptance status
Met in tests. The live check runs after publish.

## Tests / validation performed
- `pytest tests`: 3292 passed. `make lint`: passed. `make openapi-check`: matched.
- `validate-template`: valid.
- Template host plan: 1 to add, 0 to destroy.

## Evidence files produced
None.

## Boundaries
No change to what a deploy or spend session can do.

## Follow-up work
None.
