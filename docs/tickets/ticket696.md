# ticket696 — split evaluate_generated_plan_pricing into per-family pricing sections

PR: https://github.com/Bepoadewale/davdeploy/pull/696
Branch: `refactor/pricing-sections`

## Problem / goal

`evaluate_generated_plan_pricing` was a 2,396-line function with McCabe complexity 242, the highest in the codebase (PR #684 measurement). Pyright reported it as too complex to analyse. It prices every resource family in one body, so a change to one family's pricing meant reading the whole function.

## Current repo state

- `main` at `6dcc401`.

## Research / references used

- AST data-flow check of the function's top-level statements: each family section reassigns only `pricing_catalog` and `unavailable`, appends only to `lines`, `findings` and `priced_ecr_addresses`, and contains no `return`, `yield`, `nonlocal` or `lambda`. That makes a mechanical extraction safe.

## Work planned for the PR

- Move each section, unchanged, into its own function: `_group_priced_resources` (the resource loop, which also prices EBS volumes), then `_price_ecr_repositories`, `_price_ecs_express_services`, `_price_batch`, `_price_s3_buckets`, `_price_sqs_queues`, `_price_aurora`, `_price_rds_instances`, `_price_serverless`, `_price_dynamodb_tables`, `_price_nat_gateways` and `_price_interface_vpc_endpoints`.
- Share results through `_PricingRun` (lines, findings, catalog, unavailable) and `_PlanResourceGroups` (the grouped resources). Each section reads the shared values at its start and writes back the catalog and availability at its end, as the inline code did.
- `evaluate_generated_plan_pricing` keeps input validation, the early returns, the ECS shape check and the budget and status decision, in the same order.
- Lock the new values into `scripts/complexity_baseline.json`.

## Acceptance criteria

- [x] Every pricing call in the test suite returns an identical result, or raises an identical error, under the old and the new implementation.
- [x] Complexity of `evaluate_generated_plan_pricing` falls from 242 to 17.
- [x] Lint, pyright, the full suite and the OpenAPI snapshot pass.
- [ ] PR-head CI passes.

## Acceptance status

- Met: verified locally.
- Pending: PR-head CI.

## Tests / validation performed

- Differential check (scratch pytest plugin, not committed): it wrapped `evaluate_generated_plan_pricing` for the full suite. On each call it ran the `main` version of the function body and the new version on deep copies of the same arguments, with a fixed timestamp, and compared `repr()` of the result or the error type and message. 204 calls, 204 identical, 0 skipped.
- `.venv/bin/python -m pytest -q` — 2411 passed.
- `make lint` — passed. The ratchet baseline now lists `evaluate_generated_plan_pricing` at 17 and the new sections at 16–48.
- `.venv/bin/pyright` — 0 errors across configured modules.

## Evidence files produced

- `docs/tickets/ticket696.md`

## Boundaries

No pricing, approval or schema change. Section bodies are moved without edits; the file is not reformatted.

## Follow-up work

- Pyright can now analyse the sections. Running it on this module shows 8 issues it could not see before: optional values passed to `Decimal`, `int` and the log-group validators in the Batch and serverless sections. Each is guarded at runtime by `try/except TypeError` or an earlier check. Fix them before adding this module to the pyright gate.
- `_price_batch` (48) and `_group_priced_resources` (29) are the next candidates to split.
