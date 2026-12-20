# ticket702 — separate the agent backlog from status history and record AI engineering practices

PR: https://github.com/Bepoadewale/davdeploy/pull/702
Branch: `docs/agent-workspace-and-practices`

## Problem / goal

`CODEX_BACKLOG.md` (334 lines) mixed a 212-line Nova status snapshot dated 2026-11-27 and 67 completed items with 18 open items, so the file an agent reads for "what next" was mostly history. The AI engineering rules adopted in PRs #698–#701 were not written down in one place. And nobody had tested whether a new agent can work from the repository alone.

## Current repo state

- `main` at `9080b63`. Nothing in the repository references the `CODEX_*` files by path; they stay at the root because the owner's Codex setup reads them.

## Research / references used

- `CODEX_BACKLOG.md`, `AGENTS.md`, tickets 668, 669 and 677, and the fresh-agent check below.

## Work planned for the PR

- Keep open items in `CODEX_BACKLOG.md`. Move the snapshot to `docs/status/nova-status-2026-11-27.md` and the completed items to `docs/status/completed-backlog.md`, unchanged apart from link paths and a historical header.
- `docs/architecture/ai-engineering-practices.md`: each adopted rule with the mechanism that enforces it, the measure-first procedure for prompt and limit changes, and rules that do not apply yet.
- `tests/test_agent_workspace.py`: no completed items or status snapshots in the backlog; pointers resolve; the status report runs without project dependencies.
- Run a fresh-agent check and record it in `docs/status/fresh-agent-check-2026-12-08.md`. Fix what belongs here: `--report` no longer needs pydantic; the backlog points to the newest Nova ticket and warns about dated summaries; `nova-2-lite.md` explains release labels versus prompt versions.

## Acceptance criteria

- [x] Every original backlog line is kept, except the old snapshot heading, which the new file title replaces (checked by script).
- [x] Relative links resolve (`tests/test_docs_links.py`).
- [x] A fresh agent with no context chose the right next work; its gaps are fixed or listed for the owner.
- [x] `python3 scripts/nova_run_corpus.py --report` works with the system Python and no project dependencies.
- [ ] PR-head CI passes.

## Acceptance status

- Met: verified locally. Pending: PR-head CI.

## Tests / validation performed

- Line-preservation script over the old and new files: 290 non-empty lines, 1 replaced heading, 0 others missing.
- `env -i PATH=/usr/bin:/bin /usr/bin/python3 scripts/nova_run_corpus.py --report` — runs.
- `.venv/bin/python -m pytest -q` — full suite passed; `make lint`, `.venv/bin/pyright`, doc conventions, corpus check — passed.
- Fresh-agent check: one read-only agent run with a clean clone and no prior context (see `docs/status/fresh-agent-check-2026-12-08.md`).

## Evidence files produced

- `docs/tickets/ticket702.md`, `docs/status/fresh-agent-check-2026-12-08.md`

## Boundaries

Documentation, a script fix and tests. Backlog wording is unchanged; rewriting the stale first item is left to the owner.

## Follow-up work

- Owner decisions listed in `docs/status/fresh-agent-check-2026-12-08.md`: private ledger, ticket 677's protected plan result, the stale first backlog item, who dispatches protected workflows, and where the no-local-tests rule stops.
