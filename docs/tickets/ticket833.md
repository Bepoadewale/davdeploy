# ticket833: approve an auto-paused Aurora cluster without the Data API

PR: https://github.com/Bepoadewale/davdeploy/pull/833
Branch: `fix/aurora-autopause-approval`

## Problem / goal
The hosted container + PostgreSQL deploy reached `PLAN_READY_REVIEW_ONLY` with complete pricing and no approval blockers. Approval was still refused: `generated plan pricing is stale, incomplete, over budget, or mismatched`. The approval re-check assumed only a Data API cluster auto-pauses to zero. So it expected 365–1460 ACU-hours for a cluster without the Data API, but pricing (since #831) records 0–1460 for an auto-paused cluster without it.

## Current repo state
`_aurora_evidence_matches_usage` expects 0–1488 ACU-hours with the Data API and 365–1460 without it.

## Research / references used
- Hosted plan run for revision 4afeaf40: pricing COMPLETE at 3666–24405 minor units, and approval answered 409.
- A local reproduction against the PR #831 fixture traced the refusal to `_aurora_evidence_matches_usage` on the ACU-hours line (0–1460).

## Work planned for the PR
The ACU-hours line starts at 0 when the cluster auto-pauses (Data API, or a recorded 0 lower bound), else at 365. Its maximum stays 1488 with the Data API and 1460 without.

## Acceptance criteria
The container + PostgreSQL pricing evidence is approval-eligible. The existing Aurora shapes keep their exact bounds.

## Acceptance status
Met in tests.

## Tests / validation performed
- `pytest -q`: 2995 passed. The container + PostgreSQL pricing test now also asserts approval eligibility.
- `make lint` and `pyright`: passed.

## Evidence files produced
None.

## Boundaries
No change to what is priced or to the line amounts.

## Follow-up work
Re-plan and approve the hosted container + PostgreSQL deploy.
