# ticket1010: bind each GitHub installation to the workspace that connected it

PR: #1010
Branch: github-workspace-binding

## Problem / goal
The live GitHub App connection exposed one configured installation (the owner's) to every workspace. Any new sign-up could list the owner's private repository names, branches and manifest-derived hints, and only the packaging allowlist stood between them and a source token. Each installation must belong to the workspace that connected it, and every repository lookup, token and webhook must be limited to that workspace.

## Current repo state
- `GitHubAppReadOnlyConnection` accepted only `DAVDEPLOY_GITHUB_APP_INSTALLATION_ID`, and `installations()` returned it to every caller.
- `GitHubAppService.repositories` and `branches` discarded the principal.
- Webhooks were routed by a `davdeploy.organization_id` payload hint or `DAVDEPLOY_DEFAULT_WEBHOOK_ORG`.
- Packaging minted `scoped_read_token(repository)` with no workspace check.

## Research / references used
- GitHub docs: "Identifying and authorizing users for GitHub Apps". `GET /user/installations` and `GET /user/installations/{id}/repositories` return only what the authorizing user can reach.
- GitHub docs: the installation `state` parameter, and the setup/callback redirect after installation.

## Work planned for the PR
- A workspace connects by sending a GitHub user through the App's OAuth flow. The state is HMAC-signed, names the workspace and expires after 30 minutes. The API exchanges the code, drops the user token, and binds each installation of this App the user can reach, storing the repositories that user can reach in it (`authorized_repositories`, `authorized_by`, migration 46).
- Repository lists, branches, analysis, publication and packaging source tokens resolve an installation only through the caller's (or the run's) workspace bindings. Other repositories fall back to the public reader.
- Live webhooks are routed only to the workspaces bound to their installation. Unbound installations are ignored; a payload's workspace hint is honoured only by the offline fixture. `deleted` revokes a binding, and `repositories_removed`/`repository deleted` shrink it.
- The adapter takes an explicit installation per call; the configured installation ID is no longer used for access.
- `GET`/`POST /api/v1/github/connect`; a public API Gateway route for `POST /api/v1/github/webhooks` (signature-checked, throttled at 5 rps with burst 10).
- Terraform: `github_app_client_id`, `github_app_oauth_secret_arn` (JSON `client_secret` and `webhook_secret`, read at runtime), and the callback URL.

## Acceptance criteria
- A workspace that has not connected an installation sees none, cannot list its repositories or branches by ID, and cannot get a source token for its repositories.
- Connecting binds only repositories the authorizing GitHub user can reach.
- State from another workspace, tampered state and expired state are refused.
- Webhooks for unbound installations change nothing; forged workspace hints are ignored; deletion and repository removal revoke access.
- Analysis of another workspace's private repository never uses the App.

## Acceptance status
Met in tests. Live binding of the owner's workspace is recorded in docs/test/test1010.md.

## Tests / validation performed
- tests/test_github_workspace_binding.py: 8 cases, all of which fail on main.
- The full suite, `make lint` and the doc conventions check.

## Evidence files produced
- docs/test/test1010.md.

## Boundaries
- The GitHub App's web settings (public installation, callback URL, OAuth during installation, client secret, active webhook) can only be changed in GitHub's settings UI. They are listed in the test evidence as the remaining owner steps.

## Follow-up work
- Remove the hosted-packaging workspace allowlist once this is live (next PR).
