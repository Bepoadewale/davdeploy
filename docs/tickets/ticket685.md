# ticket685 — remove unused capabilities.py, guard deployment entrypoints and record the package layout

PR: https://github.com/Bepoadewale/davdeploy/pull/685
Branch: `refactor/package-layout-entrypoints`

## Problem / goal

The backend is one flat package of 83 modules (82 after this PR). Reorganising it into subpackages is risky, because 13 module paths are deployment contracts named by string in Terraform Lambda handlers, CodeBuild buildspecs, the Dockerfile, Compose and `pyproject.toml`. A rename breaks a deployment without failing any import or test. `capabilities.py` has had no importer since it was added.

Goal: decide the layout approach, make deployment-entrypoint breakage fail CI, and remove dead code.

## Current repo state

- `main` at `d2bbc89`.
- `capabilities.py`: 35 lines of provider `Protocol`s, with no references in code, tests, scripts or docs outside a historical ticket.
- Entrypoint strings: six Lambda handlers and two `python -m` runner modules in `infrastructure/terraform/serverless-control-plane/main.tf`; `main:app` in the Dockerfile and Compose; `fixture_executor:app` and `-m davdeploy.worker` in Compose; `cli:main` and `mcp:main` in `pyproject.toml`.

## Research / references used

- Local code search across `apps`, `scripts`, `tests`, `docs`, `infrastructure`, `.github`, the Dockerfile, Compose and `pyproject.toml`.
- Earlier decision records in `docs/decisions/` for the ADR format.

## Work planned for the PR

- Delete `apps/api/src/davdeploy/capabilities.py`.
- Add `tests/test_entrypoints.py`. It parses Terraform, the Dockerfile, Compose and `pyproject.toml` for module references and checks each module file exists and defines the named attribute, or has a `__main__` guard for `python -m`. It does not import Lambda modules, so it has no side effects.
- Add `docs/decisions/ADR-014-package-layout.md`: keep the flat modules; treat the 13 entrypoints as contracts; put newly extracted code in domain modules; delete unimported code.

## Acceptance criteria

- [x] `capabilities.py` is removed and nothing breaks.
- [x] Every deployment entrypoint reference is checked; a deliberately broken Lambda handler string fails the test.
- [x] The layout decision and its reasons are recorded.
- [ ] PR-head CI passes.

## Acceptance status

- Met: deletion, entrypoint test, ADR, verified locally.
- Pending: PR-head CI.

## Tests / validation performed

- `.venv/bin/python -m pytest -q tests/test_entrypoints.py` — 15 passed (14 entrypoint references plus a discovery check).
- Changing `davdeploy.lambda_policy.handler` to `davdeploy.lambda_policyx.handler` in Terraform made the test fail with "names missing module davdeploy.lambda_policyx"; the change was reverted.
- `.venv/bin/python -m pytest -q` — 2383 passed.
- `.venv/bin/python -m ruff check apps/api/src tests scripts` and `.venv/bin/pyright` — passed.

## Evidence files produced

- `docs/tickets/ticket685.md`
- `docs/decisions/ADR-014-package-layout.md`

## Boundaries

No module moves, no runtime or deployment change.

## Follow-up work

- Apply ADR-014 when splitting `ProductService` and the large policy and pricing modules.
