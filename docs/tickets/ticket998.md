# ticket998: let the plan session list HTTP APIs for adoption

PR: #998
Branch: plan-lists-apis

## Problem / goal
#994 looks up each planned create before a plan. In live drill run 4, its HTTP API lookup failed with AccessDeniedException. The plan session allowed apigateway:GET only on /apis/*, and GetApis reads /apis. After a hard stop, an unrecorded API would be created a second time, because API Gateway allows duplicate names.

## Current repo state
- The customer stack's plan role allows apigateway:GET on all resources. Only DavDeploy's session policy narrowed it.

## Research / references used
- Recovery plan run 5b769ea5's build log: "adoption lookup for aws_apigatewayv2_api failed: AccessDeniedException".

## Work planned for the PR
- Add arn:aws:apigateway:REGION::/apis to the session scope whenever a plan has API Gateway resources.

## Acceptance criteria
- The serverless session policy names /apis and still fits within 2,048 bytes.

## Acceptance status
Met; the live drill follows.

## Tests / validation performed
- tests/test_nova_plan_access.py pins the resource. Full suite: 3780 passed. make lint: passed.

## Evidence files produced
- None.

## Boundaries
- Read-only; no customer stack change.

## Follow-up work
- None.
