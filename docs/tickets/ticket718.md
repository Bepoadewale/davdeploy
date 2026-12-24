# ticket718 — let Nova blueprint revisions build their source artifact

PR: https://github.com/Bepoadewale/davdeploy/pull/718
Branch: `fix/nova-blueprint-artifact-build`

## Problem / goal

A hosted Nova plan for a Lambda blueprint needs a successful `build-artifact` run for the same approved revision (`_verified_nova_source_artifact`). The only code that creates such runs is the serverless certification path, and it required the revision to contain exactly one module, `aws-serverless-api`. Blueprint revisions cannot meet that: the blueprint needs `file_storage`, `jobs` or `events`, and one of `nosql_data` or `relational_data`. The planner turns each into a module and always adds observability and secrets-config. So no real revision could reach the first workload gate. Existing tests passed only because they rewrite the revision to a single module.

## Current repo state

- `main` at `4e98571`.

## Research / references used

- `service.py` `_create_serverless_certification_run` and `_verified_nova_source_artifact`; `module_catalogue.compose_modules`; `nova_blueprints.validate_blueprint_context`.

## Work planned for the PR

- The `build-artifact` phase accepts any approved Lambda API revision that includes the `aws-serverless-api` module. It packages the pinned repository and creates no infrastructure.
- Plan, apply, health, destroy and cleanup phases keep the exactly-one-module rule.

## Acceptance criteria

- [x] A multi-module blueprint revision can create its artifact build run.
- [x] The same revision cannot start a certification plan.
- [x] A revision without the Lambda API module still cannot build an artifact.
- [ ] PR-head CI passes.

## Acceptance status

- Met: verified locally. Pending: PR-head CI.

## Tests / validation performed

- `.venv/bin/python -m pytest -q` — 2572 passed. `make lint` (complexity baseline unchanged) and `.venv/bin/pyright` — passed.

## Evidence files produced

- `docs/tickets/ticket718.md`

## Boundaries

No change to the certification enablement switch, the workspace allowlist, or any infrastructure phase.

## Follow-up work

- Enable certification for the owner's workspace and build the `fitness-backend` adapter artifact.
