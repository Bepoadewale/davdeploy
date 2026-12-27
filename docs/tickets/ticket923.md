# ticket923: accept the ai capability for CPU and GPU inference plans

PR: #923
Branch: inference-ai-capability

## Problem / goal
Found in the eu-west-1 certification. "Self-host this small open model on CPU only and serve it as an HTTP inference API" planned `aws-cpu-inference` with required capability `ai`. After the customer approved the architecture, Terraform preparation rejected it with "workload requirements are not supported by this blueprint". The container check accepts no `ai`, and so does the VM check that GPU inference uses. Any customer who describes their model gets that dead end.

## Current repo state
- `validate_blueprint_context` treats `ai` as an unsupported extra for every blueprint.

## Research / references used
- Live revision: profile `aws-cpu-inference`, `required_capabilities: ["ai"]`. Plan run `PREPARATION_REJECTED`.

## Work planned for the PR
- For CPU and GPU inference, `ai` is the capability the profile serves, so validation drops it before checking the blueprint's shape.

## Acceptance criteria
- A CPU inference context with `ai` validates. Other blueprints still reject `ai`.

## Acceptance status
Met in unit tests. Live in the eu-west-1 CPU inference run after the deploy.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3404 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_container_web_service_blueprint.py::test_a_self_hosted_model_needing_ai_is_the_inference_profiles_own`

## Boundaries
- None.

## Follow-up work
- The planner should reject a candidate whose blueprint can't build the required capabilities, before the customer approves it.
