# ticket992: a stopped apply's final state write still refused

PR: #992
Branch: stopped-build-state-auth

## Problem / goal
After #991, the re-run interruption drill's stopped build (201994ee) logged "Terraform HTTP remote state endpoint requires auth". Terraform's final write comes before the worker records the failure: CodeBuild already says STOPPED while the run is still BUILD_STARTED, and #991 accepted STOPPED only after the failure was recorded.

## Current repo state
- #991 accepts a stopped build's state requests for 5 minutes after APPLY_BUILD_FAILED is recorded.

## Research / references used
- Build 201994ee log; no terraform_state_writes rows for its state.

## Work planned for the PR
- State requests on an apply credential accept CodeBuild IN_PROGRESS or STOPPED, with the run BUILD_STARTED or inside #991's window. Credential issuance still requires IN_PROGRESS.

## Acceptance criteria
- STOPPED with the run BUILD_STARTED is accepted; FAILED is refused.

## Acceptance status
Met in tests; live drill re-run after deploy.

## Tests / validation performed
- New phase in the apply credential route test; fails on the old code. Full suite: 3752 passed. make lint passed.

## Evidence files produced
- None.

## Boundaries
- Exact build, role, run and unexpired credential, as before.

## Follow-up work
- None.
