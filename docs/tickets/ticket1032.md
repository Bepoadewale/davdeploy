# ticket1032: live timings for the faster API

PR: #1032
Branch: live-speed-evidence

## Problem / goal
Record the hosted timings that #1031 could not measure before its deploy.

## Current repo state
- test1031.md has no live results.

## Research / references used
- Lambda REPORT lines and browser timings after apply 53214463649.

## Work planned for the PR
- Add "Live verification" to test1031.md.

## Acceptance criteria
- The record has before and after timings.

## Acceptance status
Met.

## Tests / validation performed
- `python scripts/check_doc_conventions.py`: passed.

## Evidence files produced
- docs/test/test1031.md and docs/test/test1032.md

## Boundaries
- Documentation only.

## Follow-up work
- Confirm the Lambda concurrency increase when AWS answers.
