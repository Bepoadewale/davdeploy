# Frontend/API boundary

The browser application is maintained in the private
[`Bepoadewale/davdeploy-frontend`](https://github.com/Bepoadewale/davdeploy-frontend)
repository. This repository owns the AWS-hosted control-plane API, persistence,
workers, policy, planning, provider integrations, audit and infrastructure.

## Contract

`contracts/openapi-v1.json` is the committed v1 API snapshot. `make
openapi-check` compares it with `FastAPI.openapi()` and fails on drift. An
intentional API change must update the backend implementation, tests and
snapshot, then update the frontend snapshot and contract expectations in its
own pull request.

The frontend never needs this source checkout to build. It commits the
portable contract artifact and typed client-owned models required by its
release.

## Browser configuration

Set `DAVDEPLOY_ALLOWED_FRONTEND_ORIGINS` to a comma-separated list of
explicit origins. Hosted origins must use HTTPS and must not include paths,
queries, credentials or wildcards. Localhost HTTP is accepted for development.

The browser uses `Authorization: Bearer` and the API deliberately leaves
credential-cookie CORS disabled. The allowed methods are GET, POST, PUT, PATCH,
DELETE and OPTIONS; allowed request headers are Authorization, Content-Type and
Idempotency-Key. Preview deployments do not receive API access unless their
exact origin is deliberately configured.

## Authority

Route guards, hidden controls and client form validation improve usability but
confer no authority. The API independently validates the authenticated actor,
server-side membership, tenant, operation, plan digest, policy result, approval
and scope. The browser never receives AWS credentials, GitHub App secrets,
Terraform state, model-provider secrets or execution-runner authority.

## Machine routes that bypass the edge

Browsers and the CLI use `https://api.davdeploy.tech` (the Cloudflare edge Worker).
Hosted runners call the API Gateway origin directly on these routes only:

- `POST /api/v1/terraform-state/credentials` and `POST /api/v1/nova-plan/credentials`,
  admitted for the exact trusted CodeBuild role.
- Terraform's HTTP backend on `/api/v1/terraform-state/<uuid>` (`GET`, `POST`),
  `/lock` (`POST`) and `/unlock` (`DELETE`), admitted only with Basic credentials
  while remote state is enabled. The handlers verify the short-lived, per-state
  credentials, and the application rate limiter still applies.

Measured 2026-12-24: Cloudflare's bot protection answers Terraform's Go client
from AWS addresses with a 403 challenge before the origin, which Terraform reports
as "HTTP remote state endpoint invalid auth". So `NOVA_TERRAFORM_STATE_API_URL`
is the API Gateway endpoint, not the edge domain.

## Deployment order

1. Keep `https://davdeploy.tech` as the canonical Cloudflare Pages origin.
2. Configure its build with the public API URL and browser-safe Cognito/OIDC identifiers.
3. Keep that exact origin in backend CORS and Cognito callback/logout URLs.
4. Keep the technical `pages.dev` hostname outside those authenticated allowlists.
5. Record a controlled browser journey covering login, `/api/v1/me`, invitation acceptance, plan
   creation, review permissions, and logout before broad beta use.
