# ticket905: price a container plan that carries application settings

PR: #905
Branch: price-container-settings

## Problem / goal
The live CLI certification planned the container blueprint with two variables and one secret (`go-app`, owner account 654654474502, artifact 290efaa5-910a-471b-a3e5-a37fe6c590b0). The plan stayed at `WAITING_FOR_COST_EVIDENCE` with the finding `ecs_express_pricing_shape_unsupported`. With no cost evidence it could never be approved.

## Current repo state
- `container_blueprint_shape_valid` (used by pricing) builds the container checker without the proposal. The checker therefore expects no customer settings, and the extra environment entries and secret fail its container check.

## Research / references used
- `generated_plan_container_policy.py`: `check_container_blueprint` sets the customer settings from the proposal (#900). Pricing has no proposal.

## Work planned for the PR
- For pricing only, read the customer settings from the plan's planned values: the environment entries and secrets that follow the blueprint's own. Settings cost nothing to run. Policy still checks them against the proposal before approval.

## Acceptance criteria
- A container plan with settings has the blueprint's pricing shape.

## Acceptance status
Met in unit tests. The test fails without the fix.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3347 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_app_settings.py::test_a_plan_with_settings_is_still_priced_as_the_blueprint`

## Boundaries
- No change to what policy accepts.

## Follow-up work
- Replan the certification revision and continue to apply.
