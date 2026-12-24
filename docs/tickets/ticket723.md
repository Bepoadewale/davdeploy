# ticket723 — offer Nova only the blueprint for the required database

PR: https://github.com/Bepoadewale/davdeploy/pull/723
Branch: `fix/nova-blueprint-database-binding`

## Problem / goal

The first hosted blueprint request (generated plan run `68809ec9`, 2026-12-24) failed with `PREPARATION_REJECTED`: "selected blueprint does not match the required database".
- The revision required `nosql_data` (fitness-backend, DynamoDB).
- Nova chose `serverless-api-postgres-async-v1`.
- The approved plan it reads lists every candidate module the planner considered, including `aws-relational-data`.

The database is fixed by trusted capabilities, so it should never be a model choice.

## Current repo state

- `main` at `1c82c56`.

## Research / references used

- `nova_blueprint_selection.select_blueprint`.
- `nova_blueprints.compile_blueprint` (the database check).

## Work planned for the PR

- `required_blueprint(context)` picks the blueprint from the trusted capabilities.
- The model's schema enum becomes `[that blueprint, "unsupported"]`.
- The task names the one offered blueprint and says the module list holds candidates, not modules to build.
- A mismatched choice fails as `proposal_invalid`, with the model response kept as evidence.
- The prompt version is now `nova-blueprint-selection-v2`.

## Acceptance criteria

- [x] Both database kinds are offered only their matching blueprint, and a mismatch is rejected (new parametrized test).
- [ ] PR-head CI passes.
- [ ] Hosted rerun reaches a validated proposal (after deploy).

## Acceptance status

- Met: verified locally. Pending: CI and the hosted rerun.

## Tests / validation performed

- `pytest -q` — full suite passed. `make lint` and `pyright` — passed.

## Evidence files produced

- `docs/tickets/ticket723.md`

## Boundaries

The compiler's database check stays as defence in depth. The model still chooses only between that one blueprint and `unsupported`, and sets memory and timeout.

## Follow-up work

- Rerun the hosted fitness-backend request.
