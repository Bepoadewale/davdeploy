# ticket772: an artifact from a retried plan request resolves to that request for apply

PR: https://github.com/Bepoadewale/davdeploy/pull/772
Branch: `fix/artifact-source-run-after-retry`

## Problem / goal

Gate 6's destroy plan was ready, preflighted and approved, but the apply request returned `409 current exact-plan approval and execution bindings are required`. That plan came from an explicit retry: a retry keeps the request id (`6cc938ae…`) and gives it a new `runner_run_id` (`36dc7050…`). The artifact records the runner id, so `db.get(GeneratedPlanRun, artifact.run_id)` found nothing. The apply worker's check `artifact.run_id != run.source_plan_run_id` had the same flaw. Any plan produced by a retry could never be applied.

## Current repo state

- `main` after #771. An empty `chore: start …` commit (5d91918) reached `main` when the PR script ran on `main`. It changes no files and was not force-removed.

## Research / references used

- Every other binding was checked directly against the live rows and manifest: approval digest, creator, project, revision, region, account, planning boundary and pricing evidence all matched.

## Work planned for the PR

- `_artifact_source_run` resolves the request whose id or runner id is the artifact's `run_id`, within the artifact's organization. It is used by the apply request and the apply worker's binding check. Storage verification still uses the runner id.

## Acceptance criteria

- [x] Test: a first-attempt artifact and a retried artifact resolve to their own requests; another organization or an unknown id resolves to nothing.
- [ ] PR-head CI passes.
- [ ] Hosted gate 6 apply.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,722 passed), `make lint` and `pyright`.

## Evidence files produced

- `docs/tickets/ticket772.md`

## Boundaries

- Lookup only. Every other apply binding is unchanged.

## Follow-up work

- Hosted gate 6 apply.
