# ticket765: price a refreshed bucket whose absent object-lock block is recorded as an empty list

PR: https://github.com/Bepoadewale/davdeploy/pull/765
Branch: `fix/pricing-refreshed-bucket-object-lock`

## Problem / goal

The first hosted plan that refreshes existing resources (run 712d4826) reached PLAN_READY_REVIEW_ONLY, and its automatic permission preflight passed. Approval was still blocked by `COST_EVIDENCE_INCOMPLETE` (`s3_object_lock_unpriced` on `aws_s3_bucket.uploads`). A planned bucket has `object_lock_configuration = null`, but a refreshed one records the absent block as `[]`, which the check didn't accept.

## Current repo state

- `main` after #764.

## Research / references used

- The run's saved plan, rendered with `terraform show -json`: the bucket is a no-op with `object_lock_enabled = false` and `object_lock_configuration = []`.

## Work planned for the PR

- Accept `[]` as an absent object-lock block. A non-empty block still blocks approval.

## Acceptance criteria

- [x] A test for a refreshed bucket (`[]` prices COMPLETE; a real lock block stays INCOMPLETE). It fails without the fix.
- [x] Re-evaluated on the real hosted plan with the live AWS Price List: `COMPLETE`, high $13.40/month, no findings.
- [ ] PR-head CI passes.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` and `make lint`.

## Evidence files produced

- `docs/tickets/ticket765.md`

## Boundaries

- Pricing evidence only.

## Follow-up work

- Hosted approval and apply of the refresh plan.
