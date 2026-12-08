# ticket686 — consolidate superseded strategy notes and guard documentation links

PR: https://github.com/Bepoadewale/davdeploy/pull/686
Branch: `docs/consolidate-superseded-strategy`

## Problem / goal

`docs/strategy/` held 19 files. Eight were marked "Historical strategy note. Superseded on 2026-10-08", and three of those shared filenames with their current replacements in `docs/product/` (`ideal-customer.md`, `open-core.md`, plus `product-vision.md`/`vision.md` and `product-roadmap.md`/`roadmap.md`). Readers and agents could open the superseded copy first. The four "superseded by" links were broken: they pointed at `product/…` relative to `docs/strategy/`. `docs/product/roadmap.md` numbered two steps "2".

Goal: keep the history but make the current source unambiguous, fix the links, and stop broken links recurring.

## Current repo state

- `main` at `d2bbc89`.
- Superseded notes: `product-vision`, `ideal-customer`, `open-core`, `product-roadmap`, `go-to-market`, `category-leadership`, `portfolio-integration`, `flagship-evolution-plan`. No maintained document links to them; `docs/tickets/ticket572.md` links to `flagship-evolution-plan.md`.
- Live strategy material: the numbered review `01`–`10` and `decision-log.md`.
- Root agent files `CODEX_BACKLOG.md`, `CODEX_DAILY_TASK.md`, `CODEX_WEEKLY_GOAL.md` have no in-repo references, but external agent prompts may read them by path.

## Research / references used

- Local documentation only: banners, last-change dates and inbound links for each file, and a relative-link scan of all 138 maintained Markdown files (four broken links, all in the superseded notes).

## Work planned for the PR

- Merge the eight superseded notes verbatim into `docs/strategy/superseded-2026-10.md`. It opens with an index of what superseded each note. Headings are demoted one level and the four links fixed; a script checked that every original line is present.
- Remove the eight separate files (`docs/strategy/` goes from 19 files to 12).
- Fix the roadmap's step numbering.
- Point `docs/README.md` at the archive.
- Add `tests/test_docs_links.py`: relative links in maintained Markdown must resolve. PR tickets and per-PR test evidence are excluded as historical records.

## Acceptance criteria

- [x] No superseded note shares a filename with a current document.
- [x] Every line of the eight notes is preserved in the archive.
- [x] No broken relative links in maintained docs; a test enforces it, and it fails on `main`.
- [ ] PR-head CI passes.

## Acceptance status

- Met: consolidation, link fixes, link test, verified locally.
- Pending: PR-head CI.

## Tests / validation performed

- Line-preservation script over the eight originals: 0 missing lines.
- `.venv/bin/python -m pytest -q tests/test_docs_links.py` — passes on this branch; fails on `main` with the four broken links.
- `.venv/bin/python -m pytest -q` — full suite passed (count in the PR report).

## Evidence files produced

- `docs/tickets/ticket686.md`

## Boundaries

Documentation only. The root `CODEX_*` agent files are not moved, because external agent prompts may read them by path. Historical tickets are not edited, so `ticket572.md` keeps its old link to `flagship-evolution-plan.md` (now inside the archive).

## Follow-up work

- Move the `CODEX_*` files under `docs/` once the agent prompts that read them are updated.
