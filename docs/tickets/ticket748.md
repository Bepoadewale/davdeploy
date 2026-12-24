# ticket748: bind the exact-plan apply environment through the trusted input contract

PR: https://github.com/Bepoadewale/davdeploy/pull/748
Branch: `fix/apply-contract-environment-binding`

## Problem / goal

With #747 deployed, apply build `68c37adb` was refused with `HTTP 403: Approved customer target is no longer verified`. The connection is VERIFIED, and the account and region match.

The check required `manifest.tenant.environment_id == revision.target.environment_id`, but the manifest builder writes only `organization_id`, `project_id` and `revision_id` to `tenant`. So the check fails for every real manifest. The apply contract has the same assumption: it recomputes the state scope from `manifest.tenant.environment_id`, which is always None, so the scope digest refuses.

The test fixtures added a tenant `environment_id` that production never produces, which hid both bugs.

## Current repo state

- `main` at `224c236` (after #747).

## Research / references used

- `generated_plan_artifacts` manifest `tenant` block.
- `runner_credentials._require_current_approved_apply_run`, which already compares the revision's environment scope with `remote_state.scope_sha256`.
- `nova_apply_contract` scope check.

## Work planned for the PR

- The input contract's `tenant` gains a required `environment_id`, set by the API from the trusted revision target.
- The contract recomputes the state scope from it, and it must match the approved manifest's `remote_state.scope_sha256`, which commits to the environment. A manifest that does carry `tenant.environment_id` must agree.
- The broker drops the impossible tenant comparison and requires a revision `environment_id`. The existing scope comparison stays.
- Fixtures become production-shaped. New tests reject a request environment the approved scope doesn't commit to, and a request with no environment.

## Acceptance criteria

- [x] The production-shaped broker test fails on the old source and passes on the fix; the full suite passes.
- [ ] PR-head CI passes.
- [ ] The next hosted retry gets past the input fetch.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`, `make lint`, `pyright` and `make openapi-check` pass.

## Evidence files produced

- `docs/tickets/ticket748.md`

## Boundaries

- The approved manifest and its digest are unchanged, so the already-approved artifact stays valid. The environment is still bound by the approved state scope.

## Follow-up work

- None.
