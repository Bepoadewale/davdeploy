# ticket728 — let hosted Terraform reach remote state without the Cloudflare edge

PR: https://github.com/Bepoadewale/davdeploy/pull/728
Branch: `fix/terraform-state-direct-origin`

## Problem / goal

With #727's diagnostics, the hosted Nova plan for fitness-backend logged `failure_detail=Terraform init failed with exit code 1`. No state request reached API Gateway.

Probes from inside AWS (temporary Lambda in us-east-1, deleted afterwards) narrowed it down:
- A Python client with the user agent `Terraform/1.14.7` passed Cloudflare (origin 401).
- `Python-urllib` got a Cloudflare `cf-mitigated: challenge` 403.
- The real Terraform 1.14.7 linux_amd64 binary, running `terraform init` against the state address with dummy credentials, got "HTTP remote state endpoint invalid auth" three times out of three. **No** request reached API Gateway.
- From a residential address, the same init got the origin's 401 ("requires auth").

So the zone's bot protection, which is managed outside this repository, challenges Terraform's Go client from AWS. The state routes only accepted traffic carrying the edge header.

## Current repo state

- `main` at `18ee7b2`.

## Research / references used

- `apply_api_guardrails` in `main.py`.
- `infrastructure/cloudflare/api-edge-worker/README.md`.
- `/aws/apigateway/davdeploy` access logs.

## Work planned for the PR

- `_is_terraform_state_backend_request` exempts from the edge header only:
  - `GET`/`POST` on `/api/v1/terraform-state/<uuid>`;
  - `POST` on `/lock` and `DELETE` on `/unlock`;
  - requests carrying Basic credentials while `DAVDEPLOY_TERRAFORM_STATE_ENABLED=true`.
- The handlers still verify the per-state credentials.
- The boundary is documented in `docs/architecture/frontend-api-boundary.md`.
- Operations: set `NOVA_TERRAFORM_STATE_API_URL` to the API Gateway endpoint, which the bootstrap URL already uses.

## Acceptance criteria

- [x] Authenticated state backend calls pass the edge guard. Missing or bearer credentials, other methods, non-UUID IDs, other routes, and remote state disabled stay blocked (new test).
- [ ] PR-head CI passes.
- [ ] Hosted rerun passes `terraform init` (after the deploy and the variable change).

## Acceptance status

- Met: verified locally. Pending: CI and the hosted rerun.

## Tests / validation performed

- `pytest -q` — full suite passed. `make lint` and `pyright` — passed.
- AWS-side probes as above (executed).

## Evidence files produced

- `docs/tickets/ticket728.md`

## Boundaries

- Browsers and the CLI keep using the edge.
- The alternative is to relax the Cloudflare bot setting for the zone. That's an owner decision in the Cloudflare dashboard, and Free-plan bot protection can't be exempted per path.

## Follow-up work

- Rerun the hosted plan.
