# ticket1008: record the follow-up fixes and the live unrecorded-API teardown

PR: #1008
Branch: docs-fix-all-followups

## Problem / goal
The status and readiness docs still listed four follow-ups from test1004 as open. One of them, the replan 409, was misdiagnosed as a product fault.

## Current repo state
- #1005, #1006 and #1007 are merged, and #1007 is deployed.

## Research / references used
- service.py `_existing_plan_request`: `request_plan` already replans a plan that must be planned again. The 409 came from the test script asking for a second replan of the queued run.
- The live drill, recorded in test1008.

## Work planned for the PR
- Correct the replan item in IMPLEMENTATION_STATUS.md.
- Record the three fixes in IMPLEMENTATION_STATUS.md and PAID_CUSTOMER_READINESS.md.
- Add an update note to test1004.
- Add test1008.

## Acceptance criteria
- No doc claims the replan 409, the review labels, missing Polly pricing or the teardown blind spot as open.
- The live drill's evidence is recorded.

## Acceptance status
Met.

## Tests / validation performed
- The doc convention check and `make lint` passed.
- Live: apply c3f9b269 was APPLIED_HEALTHY. Teardown 253b6387 was DESTROYED_VERIFIED and removed the planted duplicate API 6ylaraw4e8. Nothing was left.

## Evidence files produced
- docs/test/test1008.md.

## Boundaries
- Docs only.

## Follow-up work
- A teardown that changes no checked resource verifies nothing (`checked 0`).
- Releases 5 and 8.
