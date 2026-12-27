# ticket906: let a plan priced incomplete be planned again

PR: #906
Branch: replan-unpriced-plan

## Problem / goal
After #905 fixed container pricing, the live certification plan (artifact 290efaa5-910a-471b-a3e5-a37fe6c590b0) still held its old, incomplete cost evidence. `davdeploy replan` was refused: "this plan still applies". Pricing runs once, when a plan is saved. A plan without complete cost evidence can never be approved, and the customer had no way forward but a new revision.

## Current repo state
- `_replan_reason` allowed a fresh plan when a plan had expired, had no apply scope, had a failed apply, or its deployment had been torn down. Incomplete pricing was not one of these cases.

## Research / references used
- `has_complete_pricing_evidence` (`generated_plan_artifacts.py`) and the approval blockers in `service.py`.

## Work planned for the PR
- New reason `COST_EVIDENCE_INCOMPLETE`: a plan never applied, whose pricing evidence exists but is not COMPLETE, may be planned again.

## Acceptance criteria
- Such a plan can be replanned. A priced plan, or one with no pricing evidence yet, cannot.

## Acceptance status
Met in unit tests.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3350 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_nova_lifecycle_updates.py::test_a_plan_priced_incomplete_is_planned_again`

## Boundaries
- Planning only reads the customer's account. The replan limit still applies.

## Follow-up work
- Replan the certification plan through the CLI.
