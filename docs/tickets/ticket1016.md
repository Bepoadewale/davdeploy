# ticket1016: live check of workspace-bound GitHub access

PR: #1016
Branch: live-workspace-github-binding

## Problem / goal
Record the live verification of #1010 (GitHub installations bound to workspaces) and #1012 (packaging for every workspace) once both are deployed, and retire the variable names they made unused.

## Current repo state
- #1010, #1011, #1012, #1013, #1014 and #1015 are merged and deployed; apply run 53127771584 succeeded.

## Research / references used
- docs/test/test1010.md, docs/test/test1012.md and docs/test/test1015.md.

## Work planned for the PR
- Evidence in docs/test/test1016.md.
- Remove SERVERLESS_CERTIFICATION_WORKSPACE_IDS_JSON, DAVDEPLOY_GITHUB_APP_CLIENT_ID and DAVDEPLOY_GITHUB_APP_INSTALLATION_ID from the Actions classification list; no workflow reads them.

## Acceptance criteria
- A second workspace sees no installation and is refused the owner's repositories.
- The owner's workspace is bound to its installation.

## Acceptance status
Met live. See docs/test/test1016.md.

## Tests / validation performed
- Live API probes from a disposable example.com workspace. `scripts/check_actions_configuration.py` passed.

## Evidence files produced
- docs/test/test1016.md.

## Boundaries
- Connecting a new installation through OAuth needs the GitHub App's client secret and callback settings, which the owner sets in GitHub.

## Follow-up work
- After the owner enables the App's OAuth and webhook, run an end-to-end connection from a second GitHub account.
