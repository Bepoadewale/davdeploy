# ticket999: let a project plan again after a failed deploy and a failed teardown

PR: #999
Branch: replan-after-failed-teardown

## Problem / goal
Found live in the B8 drill. A deploy over resources no state recorded failed (APPLY_BUILD_FAILED). Its teardown then removed only the three resources it had recorded; none was of a checked kind, so its result (checked 0) could not be verified (APPLY_RESULT_NOT_VERIFIED). After that, neither plan could be made again ("this plan still applies") and the project was stuck.

## Current repo state
- A failed apply's plan could be made again only while that apply was the revision's newest, and only for APPLY_BUILD_FAILED.

## Research / references used
- Drill project d47f3944: apply 023527ca APPLY_BUILD_FAILED, then destroy 3ad1df8c APPLY_RESULT_NOT_VERIFIED.

## Work planned for the PR
- APPLY_RESULT_NOT_VERIFIED is replannable too.
- A plan whose apply failed may be made again while the revision's newest operation also failed, not only when that operation was its own apply.

## Acceptance criteria
- After a failed deploy and an unverified teardown, both plans can be made again.
- A later uncertain or successful operation still prevents it.

## Acceptance status
Met in tests; live recovery follows.

## Tests / validation performed
- tests/test_nova_lifecycle_updates.py: 2 new cases. Full suite: 3784 passed. make lint: passed.

## Evidence files produced
- None.

## Boundaries
- Planning only; every fresh plan is reviewed and approved again.

## Follow-up work
- A teardown that verified nothing could also look for the resources its plan names.
