# ticket698 — price Nova tokens in hosted runs and report success and cost per prompt version

PR: https://github.com/Bepoadewale/davdeploy/pull/698
Branch: `feat/nova-cost-and-success-report`

## Problem / goal

Every hosted Nova generation run in `docs/test/` reports "estimated cost unavailable". Token usage is recorded, but the hosted runtime never set `DAVDEPLOY_NOVA_INPUT_PRICE_PER_MILLION_USD`, `DAVDEPLOY_NOVA_OUTPUT_PRICE_PER_MILLION_USD` or `DAVDEPLOY_NOVA_PRICING_CATALOG_VERSION`, so the gateway cannot compute cost. There is also no way to see a success rate per prompt version, which is needed before changing attempt limits or prompts (see `docs/architecture/ai-engineering-practices.md` once added).

Goal: price every run, failed attempts included, and report success rate and cost per successful plan for each prompt version.

## Current repo state

- `main` at `0b40479`. Each generation run already writes a `UsageRecord` (`model_calls`) with prompt version, attempt count, failure code and estimated cost; token counts were in separate rows. `_aggregate_usage_and_evidence` already sums cost across attempts, but returns `None` when any attempt has no price.

## Research / references used

- AWS Price List bulk API, `AmazonBedrock/current/us-east-1/index.json`, publication `2026-12-04T18:40:17Z` (version `20261204184017`). Model `Nova 2.0 Lite`, on-demand: `USE1-Nova2.0Lite-input-tokens` $0.00033 per 1K and `USE1-Nova2.0Lite-output-tokens` $0.00275 per 1K. The global cross-region profile is cheaper ($0.0003 / $0.0025); the hosted `us.` geographic profile is billed at the regional rate.

## Work planned for the PR

- Terraform variables `nova_input_price_per_million_usd` (0.33), `nova_output_price_per_million_usd` (2.75) and `nova_pricing_catalog_version`, passed to the shared Lambda runtime environment in `serverless-control-plane`.
- `model_generation_report.py`: per prompt version, runs, successes, failures, success rate, mean attempts, tokens, total cost (failed runs included) and cost per successful plan. Unknown cost is reported as incomplete, not as zero.
- Store input and output token counts in the usage record detail, so one row describes a run.
- `GET /api/v1/usage/model-generations` for workspace members.
- Document the prices, their source and the report in `docs/architecture/nova-2-lite.md`.

## Acceptance criteria

- [x] Hosted Lambdas receive both prices and a catalog version, with a test.
- [x] The report includes failed runs in cost per successful plan, and never treats unknown cost as zero.
- [x] Ticket 625's 50,551 input / 11,460 output tokens price at $0.0482 with these rates (test).
- [x] Lint, pyright, OpenAPI snapshot, Terraform validation and the full suite pass.
- [ ] PR-head CI passes.
- [ ] After the next protected release, a hosted run reports a non-null estimated cost (not verifiable in this PR).

## Acceptance status

- Met: all but the two pending items.

## Tests / validation performed

- `.venv/bin/python -m pytest -q` — 2416 passed.
- `make lint`, `.venv/bin/pyright` — passed, 0 errors.
- `scripts/export_openapi.py --write` then the check — snapshot updated with the new endpoint and matches.
- `bash scripts/terraform-validate.sh` — passed.

## Evidence files produced

- `docs/tickets/ticket698.md`

## Boundaries

No change to generation, validation or approval. Costs are estimates from published prices, not AWS bills. Older usage rows have no token counts in their detail and show `tokens_complete: false`.

## Follow-up work

- Apply the release through the protected Terraform workflow, then confirm a hosted run records a cost.
- `app-runner-runtime` also selects Bedrock but is not the hosted path; add the same variables if it is used again.
