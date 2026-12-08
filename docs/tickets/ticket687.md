# ticket687 — split the blog out of ProductService into BlogService

PR: https://github.com/Bepoadewale/davdeploy/pull/687
Branch: `refactor/product-service-blog`

## Problem / goal

`ProductService` in `service.py` has 212 methods across about 12,200 lines and mixes unrelated domains. Splitting it in one step is too risky, so this PR takes the first bounded slice, following ADR-014 (PR #685): move one domain into its own module with no behaviour change.

The blog was chosen by measuring method groups. It has 12 methods and about 130 lines; no other `ProductService` method calls it; it uses only the database session and the audit helper; and it is outside the active Nova plan and apply path. Larger groups such as `generated_plan` (37 methods, about 3,700 lines) sit on the Nova path and are left for when that work is stable.

## Current repo state

- `main` at `d2bbc89`. Blog methods at `service.py` lines 783–911, plus `BLOG_AUTHOR_EMAILS`.
- Callers: nine routes in `main.py`, `tests/test_public_blog.py` and `tests/test_public_blog_api_access.py`.

## Research / references used

- Local code only: an AST map of `ProductService` method groups, their sizes and the calls between them.

## Work planned for the PR

- New `apps/api/src/davdeploy/blog.py` with `BlogService(db)`, generated from the existing method source with names shortened (`create_blog_post` becomes `create_post`) and the logic unchanged. `BLOG_AUTHOR_EMAILS` moves with it.
- New `apps/api/src/davdeploy/audit_log.py` with `record_audit(db, principal, …)`. `ProductService.audit` and `BlogService` both use it, so the blog does not need `ProductService`.
- `ProductService` exposes `self.blog = BlogService(db)`. Routes call `service.blog.…`, so the existing `product_service` dependency and its test override are unchanged.
- Callers updated: `main.py` (9), `tests/test_public_blog.py` (13), `tests/test_public_blog_api_access.py` (2).

## Acceptance criteria

- [x] Blog logic lives in `BlogService`; `ProductService` drops from 212 to 200 methods.
- [x] Routes, OpenAPI contract and behaviour unchanged; all existing blog tests pass.
- [x] New modules pass pyright.
- [ ] PR-head CI passes.

## Acceptance status

- Met: extraction, verified locally.
- Pending: PR-head CI.

## Tests / validation performed

- `.venv/bin/python -m pytest -q` — 2368 passed.
- `python scripts/export_openapi.py` — snapshot unchanged.
- `.venv/bin/python -m ruff check apps/api/src tests scripts` — passed.
- `.venv/bin/pyright` (configured set) and `.venv/bin/pyright apps/api/src/davdeploy/blog.py apps/api/src/davdeploy/audit_log.py` — 0 errors.

## Evidence files produced

- `docs/tickets/ticket687.md`

## Boundaries

Refactor only. No route, schema, database or audit-event change.

## Follow-up work

- Add `blog.py` and `audit_log.py` to `pyrightconfig.json` after PR #683 merges (both PRs edit the same list).
- Next candidate slices, by the same measurement: GitHub repository linking (8 methods, one external caller) and invitations (5 methods, one external caller).
