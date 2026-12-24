# ticket722 — scope serverless certification results to the project

PR: https://github.com/Bepoadewale/davdeploy/pull/722
Branch: `fix/serverless-certification-result-scope`

## Problem / goal

The first hosted Nova artifact build failed on 2026-12-24 with "Execution result URI is outside its connection, project, and run scope".
- Run `0403db1c`, CodeBuild `davdeploy-customer-executor:1797ef40-e6ab-485b-b030-393f1b203439`.
- The service wrote certification results under `davdeploy/customer/<connection>/runs/`.
- `customer-serverless-artifact-build.py` and the serverless runner contracts expect `davdeploy/customer/<connection>/projects/<project>/runs/`.

## Current repo state

- `main` at `97efb22`.

## Research / references used

- `scripts/customer-serverless-artifact-build.py` lines 100–108.
- The certification run's `prefix` in `service.py` (already project-scoped for artifacts).
- IAM grants on `davdeploy/customer/*` cover both layouts.

## Work planned for the PR

- Certification run results use the project-scoped prefix.

## Acceptance criteria

- [x] The result URI matches the builder's expected key (new test).
- [ ] PR-head CI passes.

## Acceptance status

- Met: verified locally. Pending: PR-head CI.

## Tests / validation performed

- `pytest -q` — full suite passed. `make lint` and `pyright` — passed.

## Evidence files produced

- `docs/tickets/ticket722.md`

## Boundaries

Only certification runs change. Other runners keep their paths.

## Follow-up work

- Deploy, then rerun the fitness-backend artifact build.
