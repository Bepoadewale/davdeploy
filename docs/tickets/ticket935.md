# ticket935: say which packaging step failed and what to change

PR: #935
Branch: explain-failed-packaging

## Problem / goal
A failed packaging run recorded only "Bounded CodeBuild runner failed.", which the website shows as the reason. The customer cannot tell a missing Dockerfile from a failing `npm ci`.

## Current repo state
- The image and site builders are single-command buildspecs in `serverless-control-plane/main.tf`; their role can only write their own logs, so they report nothing trusted.
- The Lambda packager prints a fixed refusal: "Serverless artifact build failed: ...".

## Research / references used
- BuildKit's failure line: `ERROR: failed to solve: process "..." did not complete successfully: exit code: N`.
- CloudWatch Logs `FilterLogEvents` with quoted terms, scoped to one stream.

## Work planned for the PR
- **Markers:** the image and site buildspecs print `DAVDEPLOY_STEP <name>` before each step:
  - image: source, dockerfile, build, size, upload
  - site: source, install, build, site-root, files, size, upload
- **`packaging_failures.py`:**
  - reads only the failed build's own stream, for the markers, Docker's failure line and the Lambda packager's refusal;
  - turns the last marker into a fixed explanation and the fix;
  - a marker counts only at the start of a line, where a Dockerfile's own output never appears;
  - Docker's line is shown with URLs and control characters removed;
  - a timeout is named.
- **Reconciliation:** a failed `build-artifact` run stores that explanation as `failure_reason`, which the website, CLI and MCP already show.
- **IAM:** the API role gets `logs:FilterLogEvents` on the three packaging log groups only.

## Acceptance criteria
- Each step's failure has its own explanation and fix.
- Nothing but the marker, Docker's one line and the Lambda refusal is read from the log.

## Acceptance status
Met in tests. Live: package a repository with no Dockerfile after deploy.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3441 passed.
- `make lint`: passed. `terraform fmt -check`: clean.

## Evidence files produced
- `tests/test_packaging_failures.py`

## Boundaries
- Older runs keep "Bounded CodeBuild runner failed.".

## Follow-up work
- None.
