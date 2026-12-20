# ticket691 — type-check blog.py and audit_log.py in CI

PR: https://github.com/Bepoadewale/davdeploy/pull/691
Branch: `quality/pyright-blog-audit`

## Problem / goal

PR #687 split the blog out of `ProductService` into `blog.py` and added the shared `audit_log.py`. Both passed pyright, but they were left out of `pyrightconfig.json` to avoid a conflict with PR #683, which edited the same list. #683 is now merged, so add both to the CI type-check gate.

## Current repo state

- `main` at `c5d632f`. `pyrightconfig.json` covers `state.py`, `credential_contracts.py` and `runner_credentials.py`.

## Research / references used

- Local code only: `pyrightconfig.json`, `docs/QUALITY_GATES.md`.

## Work planned for the PR

- Add `apps/api/src/davdeploy/blog.py` and `apps/api/src/davdeploy/audit_log.py` to the pyright `include` list.
- Update the Python row of `docs/QUALITY_GATES.md` to list what Pyright covers.

## Acceptance criteria

- [x] Both modules are in the pyright gate and pass with 0 errors.
- [ ] PR-head CI passes.

## Acceptance status

- Met: configuration and docs, verified locally.
- Pending: PR-head CI.

## Tests / validation performed

- `.venv/bin/pyright` — 0 errors across the five configured files.
- `.venv/bin/python -m pytest -q tests/test_public_blog.py tests/test_public_blog_api_access.py` — 4 passed.

## Evidence files produced

- `docs/tickets/ticket691.md`

## Boundaries

Type-check configuration and documentation only; no code change.

## Follow-up work

- Bring the runner client modules (`nova_plan_credentials.py`, `nova_apply_clients.py`, `nova_terraform_state_client.py`, 13 existing errors) into the gate after fixing them.
