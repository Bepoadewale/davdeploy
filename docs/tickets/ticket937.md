# ticket937: offer only architectures a blueprint can build

PR: #937
Branch: planner-only-buildable

## Problem / goal
The planner could select an architecture whose blueprint then refuses the plan's capabilities, such as two databases, user sign-in or AI model access in a container. The customer approved the plan and only then hit "workload requirements are not supported by this blueprint" at Nova plan generation.

Separately, any database driver in the repository added `relational_data`, even when the request named DynamoDB. A `redis` hint counted as relational data too. In the fitness-backend DynamoDB run, the Flask container's PostgreSQL driver made every serverless plan a PostgreSQL plan.

## Current repo state
- `validate_blueprint_context` held the capability rules inline; the planner did not know them.
- `_create_intent` added `relational_data` for any `database_hints`.

## Research / references used
- `nova_blueprints.validate_blueprint_context`, `nova_blueprint_selection.required_blueprint` and the profile sets of each blueprint.

## Work planned for the PR
- **`blueprint_capabilities.py`:** the one rule for what each profile's blueprint builds, in customer words. The compiler now uses it, and a test checks it equals the previous inline rule for every combination of nine capabilities.
- **Planner:** `AwsV1Planner(blueprints_only=True)` rejects a candidate with a gap, so a buildable alternative is chosen, or planning stops and names what no blueprint builds yet. The service turns it on where hosted Nova planning runs (`DAVDEPLOY_NOVA_PLAN_RUNNER_READY`). Local and fixture planning keep the general catalogue.
- **Repository drivers:**
  - PostgreSQL and MySQL map to relational data, MongoDB to NoSQL and Redis to a cache; SQLite needs no service.
  - A database named in the request is not doubled by a driver in the repository.

## Acceptance criteria
- A hosted plan is never offered when its blueprint would refuse it.
- A requested DynamoDB table is not joined by PostgreSQL from a repository driver.

## Acceptance status
Met in tests.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3450 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_blueprint_capabilities.py`

## Boundaries
- Whether a container image has a worker command is known only after packaging, and is still checked there.

## Follow-up work
- AI model access for serverless APIs is a plan setting (`model_access`), not the `ai` capability. A request that asks for AI without self-hosting is now told no blueprint builds it.
