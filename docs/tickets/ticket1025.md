# ticket1025: remove DavDeploy's own container and site builders

PR: #1025
Branch: remove-davdeploy-builders

## Problem / goal
Since #1020, customer container images and static sites build in the customer's own account. DavDeploy's account still held the old builders: `davdeploy-nova-container-image-build` (privileged) and `davdeploy-nova-static-site-build`, with their roles, logs and the API's StartBuild grant. Removing them means a customer's Dockerfile or npm scripts cannot run in DavDeploy's account at all.

## Current repo state
- No code refers to the old projects: #1020 removed their settings from the app.
- The database has 65 packaging runs on the old projects, all terminal (63 ARTIFACT_READY, 2 FAILED). None is in flight.
- The live check for #1020 built a real container in the customer's builder, `davdeploy-image-build-3964addb…`:
  - it ran under the customer's `davdeployBuilder-…` role with a 20-minute timeout;
  - the run reached ARTIFACT_READY.

## Research / references used
- docs/test/test1020.md.

## Work planned for the PR
- Delete both CodeBuild projects, their roles, role policies and log groups.
- Remove their names from the completion EventBridge rule, and their settings from the runtime config.
- Keep the API's S3 statements, which sign the builder's upload URL and verify the archive. Drop only the statements that let the API start and read the old projects.

## Acceptance criteria
- The apply destroys only these resources. After it, packaging still builds in the customer's account.

## Acceptance status
Met after deploy. Evidence is in docs/test/test1025.md.

## Tests / validation performed
- `terraform validate` and the full test suite.
- The plan's destroy list is reviewed before the apply.

## Evidence files produced
- docs/test/test1025.md.

## Boundaries
- The old log groups go with the projects. They held 14 days of logs for the 2 failed runs.

## Follow-up work
- None.
