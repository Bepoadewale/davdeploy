# ticket922: price an unsized serverless plan from DavDeploy's usage bounds

PR: #922
Branch: serverless-default-usage

## Problem / goal
Found in the eu-west-1 certification. A serverless PostgreSQL plan stopped at `WAITING_FOR_COST_EVIDENCE`, with findings for missing Aurora, S3, Lambda/HTTP API and SQS usage assumptions. No client (browser, CLI or MCP) collects those ranges, so a customer could never get a priced serverless plan. The us-east-1 certification passed them by hand through the API.

## Current repo state
- Container, static site and VM revisions get DavDeploy's fixed bounds when the customer sets none. Serverless revisions got none.

## Research / references used
- Live findings: `aurora_usage_assumptions_missing`, `s3_usage_assumptions_missing`, `serverless_usage_assumptions_missing`, `sqs_usage_assumptions_missing`.
- The serverless blueprint's fixed resource addresses (`nova_blueprints.py`).

## Work planned for the PR
- `generated_plan_serverless_defaults.py` holds bounds for the function and HTTP API, the uploads bucket and the queues. It adds the Aurora cluster (with Data API units) or the DynamoDB table, matching the blueprint's database.
- `TrustedPlanPricingContext` applies them to an `aws-lambda-api` revision, kind by kind, wherever the customer has set none.

## Acceptance criteria
- An unsized serverless revision has every assumption kind its blueprint prices. Customer values win, and other profiles are unchanged.

## Acceptance status
Met in unit tests. Live in the eu-west-1 serverless run after the deploy.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3403 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_generated_plan_pricing.py::test_an_unsized_serverless_revision_prices_from_davdeploy_bounds`

## Boundaries
- These are estimates' bounds, not limits; the spend limit and alerts stay the customer's guard.

## Follow-up work
- None.
