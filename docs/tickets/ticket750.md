# ticket750: bind the apply scope version into Nova plan requests so a scope bump gets a fresh plan

PR: https://github.com/Bepoadewale/davdeploy/pull/750
Branch: `fix/plan-request-binds-apply-scope-version`

## Problem / goal

After #749 moved the apply scope to v4, requesting a plan for approved revision f2e4cbc8 returned the existing v3 run (ed66f1ed) and its already-approved artifact (blockers `ALREADY_APPROVED`).

Plan runs are deduplicated by revision and request digest, and the request doesn't include the apply scope version. So after any scope bump, every approved revision is stuck with a plan the broker refuses to apply.

## Current repo state

- `main` at `6ab2110` (after #749).

## Research / references used

- `request_generated_plan_run`: the existing-request lookup by `(revision_id, request_sha256)`.
- `nova_plan_codebuild._validate_input_document`: the exact request-field set.

## Work planned for the PR

- New plan requests include `apply_access_policy_version`, so a scope bump yields a new request digest and a fresh plan. Repeat requests under the same version still deduplicate.
- The plan runner accepts the field (legacy requests without it still validate) and refuses a request for a different scope version, under the allowlisted `RUN_BINDING_INVALID` code.

## Acceptance criteria

- [x] Service test: the request carries the current version, and a second request deduplicates. Runner test: the current version is accepted and v3 refused.
- [ ] PR-head CI passes.
- [ ] After deploy, a plan request for f2e4cbc8 creates a fresh v4 run whose artifact is approvable.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`, `make lint`, `pyright` and `make openapi-check` pass.

## Evidence files produced

- `docs/tickets/ticket750.md`

## Boundaries

- No approval semantics change. A fresh plan still needs its own exact-plan approval.

## Follow-up work

- None.
