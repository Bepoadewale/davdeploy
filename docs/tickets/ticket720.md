# ticket720 — build Nova source artifacts on plan-only connections

PR: https://github.com/Bepoadewale/davdeploy/pull/720
Branch: `fix/nova-artifact-build-without-execution-role`

## Problem / goal

A hosted Nova plan needs a verified plan-only role on its connection (`request_generated_plan_run`) and a source-artifact build for the same revision (`_verified_nova_source_artifact`). The artifact build required the connection to hold a customer execution role. But plan-only setup refuses connections that have one ("plan-only setup requires a discovery-only connection without an execution role"). So no connection could satisfy both. The build never uses the role: the customer executor's dispatcher runs `scripts/customer-serverless-artifact-build.py` directly, and that script only packages the pinned repository into the control plane's bucket.

Observed on 2026-12-24 in workspace `78c526ff`:
- Connection `3964addb` has a verified plan role but no execution role.
- Connection `b9e6faf1` has an execution role, and plan-only setup on it returned 409.

## Current repo state

- `main` at `f5887ac`.

## Research / references used

- `scripts/customer-workload-dispatcher.sh` (`build_artifact` executes the packaging script).
- `CodeBuildCloudExecutionAdapter.required_environment` checks that keys are present, not their values.

## Work planned for the PR

- `_check_serverless_certification_connection`: every phase needs a verified AWS connection with an account; the execution role and external-ID secret are required for every phase except `build-artifact`.
- An artifact build on such a connection records empty role and external-ID values.

## Acceptance criteria

- [x] A plan-only connection can build an artifact, and cannot start a certification plan.
- [x] An unverified connection still cannot build.
- [ ] PR-head CI passes.

## Acceptance status

- Met: verified locally. Pending: PR-head CI.

## Tests / validation performed

- `.venv/bin/python -m pytest -q` — full suite passed. `make lint` (complexity baseline unchanged) and `.venv/bin/pyright` — passed.

## Evidence files produced

- `docs/tickets/ticket720.md`

## Boundaries

The certification switch, workspace allowlist, approval and commit checks are unchanged. Infrastructure phases still need the execution role.

## Follow-up work

- Deploy, then build the `fitness-backend` adapter artifact on connection `3964addb`.
