# ticket830: show customers where a healthy deployment answers

PR: https://github.com/Bepoadewale/davdeploy/pull/830
Branch: `feat/deployment-endpoint`

## Problem / goal
After a deploy reached `APPLIED_HEALTHY`, DavDeploy did not tell the customer where their workload answers: the static site's CloudFront domain, the container service's ECS Express URL, or the serverless API's stage URL. The apply health gate already reads that address from Terraform state and probes it, but drops it. Without it, a customer must open the AWS console to use what they just deployed.

## Current repo state
- `health_document` records only `contract`, `status` and `probes`.
- The dispatcher rejects any other health field.
- `GET /api/v1/generated-plan-apply-runs/{id}` returns no address.

## Research / references used
- Hosted static, container and PostgreSQL applies: the apply run detail had no address. The health gates call `site_endpoint`, `container_endpoint` and `blueprint_endpoint`, which validate each address's shape against Terraform state.

## Work planned for the PR
- `is_public_endpoint`: only an execute-api stage URL, an ECS Express URL, or an `https://*.cloudfront.net` domain.
- `health_document(..., endpoint=)` records the probed address when it is one of those.
- The three gates pass the address they probed.
- `_valid_health_outcome` accepts an optional `endpoint`, rejected unless it is a public blueprint address. No other new field is accepted.
- The apply run payload gains `endpoint`, set only for `APPLIED_HEALTHY` or `APPLIED_UNHEALTHY` and revalidated on read.

## Acceptance criteria
- A healthy or unhealthy apply shows the address its probes called. Teardowns and failed runs show none.
- Any other host, plain HTTP, a path on a site domain, or an over-long URL is never recorded or shown.
- The OpenAPI snapshot is unchanged (the payload is untyped).

## Acceptance status
Met in tests. Applies recorded before this deploy show no address until their next apply.

## Tests / validation performed
- `pytest -q`: 2974 passed, including the new `tests/test_deployment_endpoint.py` (20).
- `make lint`: passed.
- `pyright`: 0 errors.
- `make openapi-check`: matches.

## Evidence files produced
None.

## Boundaries
- The serverless API stage is IAM-authorized. Its address is shown, but calling it still needs signed requests.
- No custom domains.

## Follow-up work
The frontend shows the address on the deployment page.
