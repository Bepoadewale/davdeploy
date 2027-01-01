# ticket1030: live evidence for build limits, and the read-only GitHub App

PR: #1030
Branch: live-evidence-caps-github-app

## Problem / goal
Record the live tests of the build limits, and the GitHub App's new name and reduced permissions.

## Current repo state
- The App was named ai-platform-control-plane-pilot and held `contents:write` and `pull_requests:write`. The product requests only `contents:read` tokens.

## Research / references used
- The live checks quoted in docs/test/test1028.md, test1029.md and test1030.md.

## Work planned for the PR
- Append live results to test1028 and test1029.
- State in governed-integrations.md which permissions the desired-state publisher would need.

## Acceptance criteria
- The App is named DavDeploy, holds only `contents:read` and `metadata:read`, and the product still reads repositories.

## Acceptance status
Met.

## Tests / validation performed
- Documentation only. Live checks are in docs/test/test1030.md.

## Evidence files produced
- docs/test/test1030.md.

## Boundaries
- No code change. The desired-state publisher stays disabled.

## Follow-up work
- None.
