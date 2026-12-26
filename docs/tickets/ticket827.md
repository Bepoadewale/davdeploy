# ticket827: plan browser-only frontends as static websites

PR: https://github.com/Bepoadewale/davdeploy/pull/827
Branch: `fix/static-frontend-wording`

## Problem / goal
A customer asked DavDeploy to host a Vite React single-page app (davdeploy-frontend) as a static website with a 50 USD budget. Intent extraction labelled the workload `web_frontend`, and the planner only treated `static*` wordings as static, so the request failed with "no viable architecture ... workload needs a runtime, not static hosting". Customers often describe a built SPA as a frontend, so this wording has to reach the static website blueprint without operator help.

## Current repo state
`planner.is_static_workload` accepts only workload types whose first word is `static`. The static candidate is rejected for any other wording.

## Research / references used
- The live intent spec from this request: `workload_type: web_frontend`, with `containerized`, `stateful`, `event_driven` and `multi_service` all false.
- The static site build in `infrastructure/terraform/serverless-control-plane/main.tf` already runs `npm ci` and `npm run build` when the repository has a build script, and publishes the first of `dist`, `build`, `out`, `public` or `_site` that contains `index.html`.

## Work planned for the PR
- Add `is_client_frontend_workload`: a wording made only of frontend words (web, app, site, client, single page, react, vue, vite, svelte, angular), containing a frontend marker (`frontend`, `spa`, `jamstack`, or "single page").
- Add `hosts_statically(spec)`: static wordings as before, or a frontend wording with no runtime signal (not containerized, stateful, event-driven or multi-service).
- Use `hosts_statically` for the static candidate's rejection rule.

## Acceptance criteria
- `web_frontend`, `frontend`, `single-page app`, `React SPA`, `vite_spa` and `jamstack_site` select `aws-s3-cloudfront-static` at 50 USD.
- A frontend wording with any runtime signal does not select static hosting.
- `frontend_api`, `web_app` and `page_server` are not frontend wordings.
- Existing static and runtime planner tests are unchanged and pass.

## Acceptance status
Met.

## Tests / validation performed
- `pytest -q`: 2954 passed.
- `make lint` passed (complexity ratchet).
- `pyright`: 0 errors.

## Evidence files produced
None beyond the tests.

## Boundaries
- Server-rendered frontends must still be described with a runtime. If one reaches static hosting anyway, packaging fails closed because the build must produce `index.html`.
- No change to intent extraction or the static blueprint.

## Follow-up work
A hosted static deploy and teardown of davdeploy-frontend (npm build path) once this is deployed.
