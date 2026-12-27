# ticket924: price Lambda requests in regions that spell the unit "Request"

PR: #924
Branch: regional-unit-spelling

## Problem / goal
Found in the eu-west-1 certification, once #922 supplied the usage bounds. The serverless plan's only remaining pricing finding was `regional_price_ambiguous` on `aws_lambda_function.api_function`. The AWS Price List publishes Lambda requests with unit `Requests` in us-east-1 but `Request` in eu-west-1, and the rate parser requires an exact unit.

## Current repo state
- `_parse_regional_product` compares `unit` to one expected string.

## Research / references used
- Live Price List: us-east-1 `Request | AWS-Lambda-Requests | Requests=0.0000002000`, eu-west-1 `EU-Request | AWS-Lambda-Requests | Request=0.0000002000`.

## Work planned for the PR
- `_UNIT_SPELLINGS` maps `Requests` to both spellings. The rate keeps the canonical unit.

## Acceptance criteria
- Both spellings parse as `Requests`, and other units are still rejected.
- Every catalog rate the blueprints use resolves for eu-west-1 against the live Price List.

## Acceptance status
Met. A live probe of all 28 catalog rate methods for eu-west-1 resolved each one.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3406 passed.
- `make lint`: passed.
- A live probe of the catalog rate methods in eu-west-1: all resolved.

## Evidence files produced
- `tests/test_generated_plan_pricing.py::test_a_regional_unit_spelling_is_the_same_unit`

## Boundaries
- None.

## Follow-up work
- None.
