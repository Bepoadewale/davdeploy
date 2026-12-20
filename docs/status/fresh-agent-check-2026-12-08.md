# Fresh-agent workspace check — 2026-12-08

Rule 31 in [AI engineering practices](../architecture/ai-engineering-practices.md):
a new agent should understand the workspace without prior conversation.

## Method

A new agent got a clean clone of PR #702's branch and one instruction: pick up
the next piece of work as the repository's own files direct, establish the
current state from the files alone, and write a plan without implementing it.
It was read-only, with no network, AWS, GitHub or model access, and it was told
nothing about the project.

## Result

It oriented in about 20 reads across about 15 files and chose the right work:
the first P1 item, "Complete the first hosted Nova plan". It found that the
current blocker is the open last step of `docs/tickets/ticket677.md`, a
protected plan that decides why the control-plane plan role gets
`lambda:GetFunction` AccessDenied. It also found that no repository file
records that step running. Most of its effort went into rebuilding that
blocker from tickets 668, 669 and 677, because the backlog does not state it.

It found these entry points clear: `AGENTS.md`, the shortened
`CODEX_BACKLOG.md`, the consistent ticket structure with follow-up sections,
and the corpus workflow.

## Gaps found and what changed

| Gap | Status |
|---|---|
| `scripts/nova_run_corpus.py --report` failed in a checkout without the project's virtualenv (`No module named 'pydantic'`), although `--report` only reads JSON. | Fixed in PR #702: `--report` needs only the standard library; `tests/test_agent_workspace.py` checks it runs with pydantic unavailable. |
| `ai-engineering-practices.md` referred to this file before it existed. | Fixed: this file. |
| "Newest file in `docs/test/`" pointed to test677 (2026-12-05), while PRs #680–#701 had no Nova evidence. | Backlog now also points to the newest Nova ticket's follow-up section. |
| Release labels ("v116") and prompt versions (`terraform-nova2-contract-v113`) were easy to confuse. | Explained in [Nova 2 Lite](../architecture/nova-2-lite.md#hosted-run-corpus). |
| `PROJECT_STATUS.md` (root, "As of 2026-11-26 … PR #420") reads as current. | Backlog now warns to check dated summaries against the newest ticket. |

## Open for the owner

These need a decision or information only the owner has:

1. **Private ledger.** Tickets 668 and 677 point to a ledger outside the
   repository for full run evidence. A fresh agent cannot read it. Move the
   non-sensitive parts into `docs/test/`, or say in `AGENTS.md` that it exists
   and what it holds.
2. **Has ticket 677's protected plan run?** No file records it. Record the
   result in a `docs/test/` file, whatever it is.
3. **Stale first backlog item.** The first P1 item still says that "As of
   2026-11-26 … no authenticated session or hosted plan exists". Hosted runs
   since then contradict it. Rewrite it as the next action.
4. **Who dispatches protected workflows.** Nothing says who may trigger
   `terraform-plan.yml` and `terraform-apply.yml`, or how.
5. **Where the "no local test suites" rule stops.** `AGENTS.md` asks for
   focused local tests, then says not to run local suites for the active Nova
   goal. Say which changes count as Nova goal work.
6. **Ticket 677's acceptance list disagrees with itself** on CI status.
7. **Ticket numbering gaps** (678, 679, 688–690): these are open PRs not yet
   merged and Dependabot PRs, which are exempt. `docs/tickets/README.md` could
   say so.
