# AI engineering practices

How davdeploy applies a set of external rules for building with models and
coding agents. Each applied rule names the mechanism that enforces it, so the
rule holds without anyone having to remember it. Rule numbers refer to the
32-rule list reviewed on 2026-12-08 (model cost, retrieval, coding-agent
verification and agent workspace design).

## Measure before changing the model workflow

These rules govern Nova Terraform generation, the one model-driven step on the
customer path.

| Rule | Practice here | Enforced by |
|---|---|---|
| 4, 6 Track cost per task; optimize cost per successful task | Every generation run records tokens, attempts, outcome and estimated cost, failed attempts included. Cost per successful plan divides all spend for a prompt version, failed runs included, by validated proposals. Unknown cost is flagged, never counted as zero. | Hosted token prices from the AWS Price List in `infrastructure/terraform/serverless-control-plane` ([Nova 2 Lite](nova-2-lite.md)); `GET /api/v1/usage/model-generations`; `tests/test_model_generation_report.py` |
| 3 Benchmark on actual work | Hosted runs recorded in `docs/test/` and `docs/tickets/` form a replay corpus, not synthetic cases alone. | `scripts/nova_run_corpus.py`; `tests/fixtures/nova_hosted_runs.json`; `tests/test_nova_hosted_runs.py`, which fails if evidence gains a run the corpus lacks or a recorded failure class stops being reportable |
| 24 Do not add autonomy to an unreliable workflow | Raise attempt limits, deadlines or other autonomy only with hosted evidence that the change recovers runs. As of PR #699, no hosted run in the corpus has produced a validated proposal, and every run since prompt v79 used all five attempts. | Named limits in `terraform_generation.py` and `model_gateway.py`; `tests/test_documented_limits.py` keeps the documented limits equal to the code |
| 5 Re-evaluate after pricing or capability changes | Prices carry a catalog version. Update the three Terraform price variables together when AWS publishes new prices, and rerun the corpus report. | `nova_pricing_catalog_version`; the gateway refuses prices without a catalog version |

Before changing the prompt, the attempt limit or the model:

1. Run `python scripts/nova_run_corpus.py --report` and note the current
   version's runs, success rate and cost.
2. After the change ships, record its hosted run as run `<id>` with its full
   prompt version in the PR's `docs/test/` evidence, then run
   `python scripts/nova_run_corpus.py --update`.
3. State in the PR whether the new version did better than the corpus, using
   the report, not a single impression.

## Turn repeated mistakes into checks

| Rule | Practice here | Enforced by |
|---|---|---|
| 14, 15 Automated checks over instructions | A doc or code drift that happened once gets a test. | `tests/test_documented_limits.py` (doc limits = code), `tests/test_docs_links.py`, `tests/test_entrypoints.py`, `tests/test_terraform_backends.py`, `tests/test_supply_chain.py` |
| 14 Widen type checking | New and split modules join the gate; the gate only grows. | `pyrightconfig.json`. Next slice: `generated_plan_policy.py` (70 errors, PR #701) |
| 16 Keep the codebase clean | Functions do not get more complex; large ones are split with differential checks against `main`. | `scripts/check_complexity.py` ratchet in `make lint` |
| 17 Restrict dangerous APIs | Models propose; typed validation, policy, approval and bounded runners execute. | [Agent guide](../../AGENTS.md) product rules; plan policy and pricing gates |
| 19, 23 Require evidence | Every PR carries exact commands, outcomes and unverified behaviour. | PR verification report check in CI; PR-numbered tickets |
| 21 Reusable tools over repeated instructions | Recurring workflows are scripts with tests. | `scripts/nova_run_corpus.py`, `scripts/check_complexity.py`, `scripts/check_doc_conventions.py` |

## Agent workspace

| Rule | Practice here | Enforced by |
|---|---|---|
| 28 Separate persistent instructions from task state | `AGENTS.md` holds standing rules. `CODEX_BACKLOG.md` holds open work only. Status snapshots and completed items live in `docs/status/`. | This layout; `tests/test_agent_workspace.py` keeps completed items and status snapshots out of the backlog |
| 29 Durable intermediate outputs | Tickets and test evidence record goal, state, validation and follow-up per PR, so a later session resumes from files. | Ticket and evidence conventions in `AGENTS.md`, checked by `scripts/check_doc_conventions.py` |
| 31 A new agent must understand the workspace without prior conversation | Checked by giving a fresh agent the repository and no other context. The result and the gaps it found are in `docs/status/fresh-agent-check-2026-12-08.md`. | Repeat after large reorganisations |
| 25, 30, 32 One agent and plain files before orchestration | Work runs as single-agent PRs with Markdown and scripts; no multi-agent orchestration. | None needed until concurrency requires it |

## Rules that do not apply yet

- **8–13 Retrieval and RAG.** davdeploy does not retrieve documents for the
  model. Nova receives typed, trusted context built by the service.
- **7 Routing between models.** There is one real model (Nova 2 Lite) and a
  labelled fixture. Revisit if a second model is added.
- **26 Selective context** is already met: repair requests carry only
  sanitized error codes and allowlisted paths.
- **2 Reasoning effort** is untested. Nova's reasoning mode is not used. The
  only candidate is Terraform generation; test it against the corpus before
  adopting it.
- **22 Property-based testing** is not used. The lifecycle state machine
  (`state.py`) and pricing are the candidates if added.
