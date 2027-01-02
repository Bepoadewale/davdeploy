# DavDeploy CLI

Customers install one small package. It holds only the CLI: not the server, and not the local MCP server.

```sh
uv tool install https://github.com/Bepoadewale/davdeploy/releases/download/cli-v1.0.1/davdeploy_cli-1.0.1-py3-none-any.whl
davdeploy auth login
davdeploy projects
```

`davdeploy projects` lists project ids, which most commands need.

## Sign in

`davdeploy auth login` opens the website. The person signs in as usual and presses Allow. The CLI never
sees a password. Over SSH, `davdeploy auth login --no-browser` prints the address instead, and takes the
return address pasted back. [ADR-017](decisions/ADR-017-agent-access.md) has the design.

- **Kept in** the system's password store: Keychain, Windows Credential Manager or Secret Service. Where there is none, such as a server, it is a file only the user can read, and the CLI says so.
- **Access** lasts an hour and is renewed by itself. It ends 90 days after signing in, or after 30 days without use.
- **Sign out** with `davdeploy auth logout`, or disconnect the CLI on the website under Agents and CLI.
- `davdeploy auth status` shows the workspace.

The CLI uses `https://api.davdeploy.tech` unless `DAVDEPLOY_API_URL` says otherwise, and never sends a
session to a different API. Signed in, it calls the API under `/cli`, which refuses what the CLI has no
command for: members, credentials, billing, data deletion and connected apps. `DAVDEPLOY_TOKEN` and
`--token` still go straight to the API, for automation.

A session saved by an older CLI is not used. On a Mac, remove it with
`security delete-generic-password -s davdeploy-cli-session-v1`.

## Publish a version

Change `VERSION` in `scripts/build_cli_package.py`, merge, then push the tag `cli-v<version>`. The
`CLI package` workflow installs it on Linux, macOS and Windows before it publishes. Then change the
address on the website's Agents and CLI page.

## Review and approve an exact generated plan

Use the artifact identifier to retrieve the safe review summary, then approve
only the manifest digest shown for that artifact:

```sh
davdeploy get-generated-plan-artifact --artifact-id ARTIFACT_ID
davdeploy approve-generated-plan \\
  --artifact-id ARTIFACT_ID \\
  --manifest-sha256 MANIFEST_SHA256
```

The review endpoint returns plan summaries and evidence, not saved-plan bytes
or sensitive state. Approval is bound to the immutable manifest digest. DavDeploy
rechecks the artifact's target, proposal, configuration, provider schema,
policy, saved-plan and regional pricing evidence; this command does not apply
infrastructure. Apply remains a separate authorized action with its own gates.

## Progress while a command waits

A command that waits shows an estimated percentage on stderr: a moving bar in a terminal, or a line every 10 seconds in a log or an agent's shell. The JSON result stays alone on stdout. The MCP server sends `notifications/progress` once a second to a client that passes a `progressToken`.
