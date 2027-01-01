# ticket1023: a public route for /healthz/deep, and a named gate

PR: #1023
Branch: deep-health-route

## Problem / goal
The first apply with the post-deploy gate (#1019, run 53163149195) got 403 from `/healthz/deep` for 5 minutes, rolled the Lambdas back, and failed. There were two causes:
- API Gateway has a public route only for `GET /healthz`. `/healthz/deep` fell to `$default`, whose Cognito JWT authorizer answers 401.
- Cloudflare refuses the default `Python-urllib/3.12` user agent with 403. The gate used it.

## Current repo state
- `aws_apigatewayv2_route.health` is `GET /healthz` without authorization.
- `post_deploy_gate.py` sends only `Cache-Control`.

## Research / references used
- `curl -A Python-urllib/3.12 https://api.davdeploy.tech/healthz` returns 403, and `-A davdeploy-post-deploy-gate` returns 200.
- `curl https://api.davdeploy.tech/healthz/deep` returns 401 `{"message":"Unauthorized"}`, the API Gateway authorizer.

## Work planned for the PR
- Add `aws_apigatewayv2_route.deep_health`, `GET /healthz/deep` without authorization.
- Send `User-Agent: davdeploy-post-deploy-gate` from the gate.

## Acceptance criteria
- The next apply's gate gets 200 from `/healthz/deep` with every check ok.

## Acceptance status
Met after deploy. Evidence is in docs/test/test1023.md.

## Tests / validation performed
- tests/test_deep_health.py covers the user agent and the route.

## Evidence files produced
- docs/test/test1023.md.

## Boundaries
- The endpoint returns only check names and ok or failed, never a secret or its name.

## Follow-up work
- Repoint the Route 53 uptime check once the route is live.
