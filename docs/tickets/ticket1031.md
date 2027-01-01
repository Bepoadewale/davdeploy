# ticket1031: make the API faster

PR: #1031
Branch: faster-api

## Problem / goal
Signed-in API calls took about 350 ms on the server and new Lambda instances took 5.6 s to start.

## Current repo state
- Each request built a new JWKS client, so it downloaded Cognito's signing keys every time.
- Each database session began and rolled back a transaction, even when it only read. `/api/v1/me` made 7 Data API calls.
- The Lambda package held no compiled Python files, so every cold start compiled each module again.
- The API Lambda had 1,024 MB, about 0.6 of a vCPU.

- The History page sent three requests per project: 151 of the 152 failed requests on 2026-12-28. Cloudflare also blocks an address after 20 API requests in 10 seconds.

## Research / references used
- Lambda REPORT lines for davdeploy-api, last 7 days: 29,157 requests, p50 352 ms, p95 1,232 ms, median init 5,595 ms, 498 cold starts.
- The deployed package: 1,920 .py files, 0 .pyc files.
- PostgreSQL READ COMMITTED: each statement has its own snapshot.

## Work planned for the PR
- Share one verifier per issuer and audience.
- Begin a Data API transaction only for a write, a row lock or a function with side effects.
- Ship unchecked-hash .pyc files and raise the API Lambda to 1,769 MB (one vCPU).
- Add `GET /api/v1/workspace/plan-history`: ten projects per request, each with its revisions, plan runs and apply runs.

## Acceptance criteria
- A page of History takes one request, with the same visibility rules as the per-project lists.
- Reads use one Data API call per statement; writes and locks still run in a transaction.
- Median request time and cold start are lower after deploy.

## Acceptance status
Met in tests. Live timings are recorded in docs/test/test1031.md after deploy.

## Tests / validation performed
- `pytest tests`: 3,888 passed, 1 skipped.

## Evidence files produced
- docs/test/test1031.md

## Boundaries
- One read-only route is added; no schema or permission changes. Writes and row locks keep their transactions.

## Follow-up work
- Record live timings after deploy.
