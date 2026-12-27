# ticket899: bring the documentation up to date (27 December 2026)

PR: #899
Branch: docs/current-state-2026-12-27

## Problem / goal
The owner asked for the repository documentation to be made current. The README and status pages still said customer-workload execution was disabled and no deploy role existed. Since then, every blueprint has been deployed and torn down through the hosted product, in two customer accounts, and customers now connect with one stack and get spend alerts.

## Current repo state
- `README.md` dated from 8 December; `docs/IMPLEMENTATION_STATUS.md` stopped at 25 December; `PROJECT_STATUS.md` at 26 November.
- `CODEX_BACKLOG.md` listed done work as open.
- Both AWS connection guides described separate discovery, plan-only and apply stacks behind feature flags.
- `CUSTOMER_BETA.md` said deployment was unavailable.

## Research / references used
- Merged PRs #769–#898, read with `git log`.
- The blueprint registry in `apps/api/src/davdeploy/nova_blueprints.py`, and the region checks in each blueprint.
- `customer-connect.yaml`, `customer-nova-apply-role.yaml`, and the `sts:AssumeRole` statements in `serverless-control-plane/main.tf`.
- `spend_limit_service.py` and `spend_limits.py`.

## Work planned for the PR
- **Rewrite** the current-state parts of `README.md`, `CODEX_BACKLOG.md`, `docs/customer-aws-connection.md`, `docs/architecture/customer-aws-connection.md` and `docs/CUSTOMER_BETA.md`.
- **New dated sections:** a 27 December section in `docs/IMPLEMENTATION_STATUS.md`, and a current section in `PROJECT_STATUS.md`, whose November content is nested as history.
- **Status updates:** `docs/product/COMPOSED_EXECUTION_GOAL.md` (gate status), `docs/product/roadmap.md`, `docs/README.md`, three rows of `AI_INFRASTRUCTURE_PLATFORM_GOAL.md`, `NOVA_EXECUTION_ADR.md`, `OPERATIONS_READINESS.md`, `DEVELOPMENT_WORKFLOW.md` and the bootstrap README.
- **Historical banners** on `CURRENT_STATE_AUDIT.md`, `EXECUTION_READINESS_MATRIX.md`, `NOVA_CAPABILITY_EVIDENCE_MATRIX.md` and `cloud-pilot.md`.
- **New pages:** `ADR-016` (one customer stack) and `docs/architecture/spend-limits.md`. ADR-015 gets a note on later changes.
- **`AGENTS.md`:** the one-stack rule, the deploy-role change checklist, and "AWS sends what AWS can send".
- Dated records in `docs/test/`, `docs/tickets/`, `docs/status/` and `docs/strategy/` are left unchanged.

## Acceptance criteria
- No living doc says customer deployment is disabled or that no deploy role exists.
- Claims match the code: blueprints, the `us-east-1` limit, session names, spend states.
- Links resolve, and the documentation checks pass.

## Acceptance status
Met. A search for the stale phrases finds them only in dated history or in marked historical sections.

## Tests / validation performed
- `python scripts/check_doc_conventions.py`: passed.
- A relative-link check over all 23 changed Markdown files: all resolve.
- `pytest tests`: 3293 passed. The first CI run failed `test_backlog_points_to_current_status_and_history`, because the backlog rewrite dropped the `nova_run_corpus.py --report` pointer; it is restored.

## Evidence files produced
None (documentation only; no customer workload run).

## Boundaries
Documentation only. No runtime, template or infrastructure change.

## Follow-up work
The open items in `CODEX_BACKLOG.md`, including writing `docs/test/testN.md` again for live workload runs.
