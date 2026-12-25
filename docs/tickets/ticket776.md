# ticket776: a destroy after an interrupted teardown removes what remains of the approved resources

PR: https://github.com/Bepoadewale/davdeploy/pull/776
Branch: `fix/policy-partial-destroy`

## Problem / goal

The first gate 6 destroy apply stopped partway (#775 fixes the cause). The mapping, the API and its children were deleted; 8 resources remain. A fresh destroy plan (`terraform plan -destroy` against the live state, evaluated locally) was denied:

- the inventory check (#771) required the deletes to equal the full proposal;
- 8 `resource_ownership_record_invalid`: the untaggable-resource records describe resources that no longer exist.

Without this change an interrupted teardown could never be finished.

## Current repo state

- `main` after #775.

## Research / references used

- Local evaluation with the run's own proposal, ownership scope and records: full destroy, partial destroy and refresh plans.

## Work planned for the PR

- A destroy-only plan may delete a non-empty subset of the approved inventory, and nothing outside it.
- In a destroy-only plan, an ownership record whose resource is not being deleted (already removed) is skipped, provided it names an approved proposal resource of its type. Records of resources being deleted are validated as before. Plans that keep resources are unchanged.

## Acceptance criteria

- [x] Tests: a subset destroy is allowed; a destroy outside the proposal is refused; a record of a removed resource is skipped; a record outside the proposal is refused; a kept plan still requires every record to name a planned resource. Both new tests fail without the fix.
- [x] Local evaluation: partial destroy (8) and full destroy (20) give `REVIEW_REQUIRED` (`destructive_change_requires_review` only); refresh gives `ELIGIBLE_FOR_HUMAN_REVIEW`.
- [ ] PR-head CI passes.
- [ ] Hosted gate 6.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,727 passed), `make lint` and `pyright`.

## Evidence files produced

- `docs/tickets/ticket776.md`

## Boundaries

- Destroy-only plans only. Deleted resources still need the ownership tags or an exact record.

## Follow-up work

- Hosted gate 6.
