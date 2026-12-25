# ticket803: health probes wait out a resuming scale-to-zero database

PR: https://github.com/Bepoadewale/davdeploy/pull/803
Branch: `fix/health-waits-for-paused-aurora`

## Problem / goal

The PostgreSQL blueprint's Aurora cluster scales to zero and auto-pauses after 900 s idle. The in-place update ran about 24 minutes after the healthy deploy, so gate 5 probed a paused cluster. Every database-backed probe got 503 (`HTTP_503`, `WRITE_HTTP_503`, `ENQUEUE_HTTP_503`), and the update was recorded `APPLIED_UNHEALTHY` although the workload was fine once the cluster resumed.

## Current repo state

`main` at `1d81593` (PR #802).

## Research / references used

- `ServerlessDatabaseCapacity` was 0.0 from 17:36 to 17:39 UTC and 1.0 from 17:40, when the probes woke it.
- The app maps a dependency exception, here the Data API's resume, to 503.
- AWS documents a resume time of about 15 s.

## Work planned for the PR

- `_ProbeContext.call` retries a 503 with backoff (5, 10, 20, 20 … s) within 90 s.
- It retries only repeatable calls: GET, HEAD, DELETE, and writes that carry the probe's idempotency key. A dependency still down after the bound is a failed check.

## Acceptance criteria

- [x] A database resuming after 20 s passes every probe, with exactly one record and one job written.
- [x] A dependency that stays down fails within the bound.
- [x] A non-repeatable write is never retried.
- [x] The new test fails without the fix.
- [x] Suite, lint and pyright pass.

## Acceptance status

Met locally. A healthy hosted update follows the deploy.

## Tests / validation performed

`pytest`: 2,777 passed.

## Evidence files produced

None.

## Boundaries

Gate 5 probe transport only.

## Follow-up work

A second in-place update with a healthy result, then the verified teardown.
