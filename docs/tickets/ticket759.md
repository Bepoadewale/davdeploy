# ticket759: bind the role profile version into Nova plan requests so a profile bump gets a fresh plan

PR: https://github.com/Bepoadewale/davdeploy/pull/759
Branch: `fix/plan-request-binds-role-profile-version`

## Problem / goal

#757 raised the role profile to v6 without changing the session scope (v6). A plan request for the approved revision then deduplicated to the previous plan, whose apply had already failed, and returned `ALREADY_APPROVED`. That was the same trap #750 closed for the scope version. A permission profile change must mean a fresh plan, preflight and approval.

## Current repo state

- `main` at `a89749d` (after #758).

## Research / references used

- `hosted_gate4.py`: `artifact 200 approval_allowed False blockers ['ALREADY_APPROVED']` at 21:37:53.

## Work planned for the PR

- Plan requests also carry `apply_role_profile_version`.
- The runner's version-binding check covers both fields through `_bound_permission_versions`. Older requests without the fields still validate, and a stale version is refused (`RUN_BINDING_INVALID`).

## Acceptance criteria

- [x] The service test records both versions. A runner test accepts the current profile version and refuses v5.
- [ ] PR-head CI passes.
- [ ] After deploy, a fresh plan is created and its preflight passes.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,659 passed), `make lint`, `pyright` and `make openapi-check`.

## Evidence files produced

- `docs/tickets/ticket759.md`

## Boundaries

- No approval semantics change.

## Follow-up work

- None.
