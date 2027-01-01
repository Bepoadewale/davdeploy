# ticket1006: price Polly usage in the estimate

PR: #1006
Branch: price-polly-usage

## Problem / goal
A container service granted Polly (the pinned fitness-backend) had no Polly line in its estimate. The review said so, but the estimate's maximum was optimistic.

## Current repo state
- Polly was a review finding only: "AWS usage charges are not in the plan estimate".

## Research / references used
- The AWS service reference for polly:SynthesizeSpeech has no engine condition key, so the grant allows every voice engine.
- The AWS price list for AmazonPolly:
  - us-east-1: standard $4, neural $16, generative $30 and long-form $100 per million characters.
  - eu-west-1 and ap-southeast-2: standard and neural only.
  - eu-west-1's neural product is listed under another product family.

## Work planned for the PR
- A catalogue lookup per voice engine, by exact usage type, that accepts each product's own family.
- The costliest engine the region offers.
- A Polly line for a service with the speech grant: 0 to 500,000 characters a month at that engine's rate.
- The review finding now states the allowance.

## Acceptance criteria
- A service with the grant has exactly one Polly line, $0 to $50 a month in us-east-1; one without has none.
- A region with no Polly price is not priced at nothing.

## Acceptance status
Met.

## Tests / validation performed
- tests/test_polly_pricing.py: 4 cases, with a real local plan of the worker blueprint with Polly as a fixture; they fail on main.
- The real price list: us-east-1 long-form ($50), us-west-2 and eu-central-1 generative ($15), eu-west-1 and ap-southeast-2 neural ($8).
- Full suite: 3800 passed. make lint and the doc check passed.

## Evidence files produced
- tests/fixtures/container-worker-polly/plan.json.

## Boundaries
- Pricing and review text. The grant is unchanged.

## Follow-up work
- The customer cannot yet set their own Polly usage bounds.
