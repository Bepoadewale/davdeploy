# Agent Client Strategy

General AI tools can reason about infrastructure. davdeploy keeps the durable customer context and the safety controls that those tools should not own.

```text
human web UI, CLI, Codex, Claude, Cursor, or another agent
  → davdeploy REST API or MCP server
  → typed request, policy, immutable plan, independent approval
  → bounded executor and observed result
```

The product stores the organisation boundary, projects, approved cloud target, plans, approvals, observed state, and audit history. A general AI client can ask it to analyse, compare, plan, inspect, diagnose, or propose. It cannot use davdeploy to self-approve a protected change, obtain cloud credentials, run arbitrary Terraform, run `kubectl`, or read unrestricted secrets.

## Local V1 interfaces

- **REST API:** the web UI and other clients use the same authenticated API.
- **CLI:** `davdeploy` forwards the caller's bearer token (`DAVDEPLOY_TOKEN`, or the session from `davdeploy auth login`) to that API. It drives the whole customer lifecycle with the web app's own requests: `create-project`, `start-plan`, `decide-revision`, `package-source`, `request-generated-plan` (add `--destroy` for teardown), `lifecycle-status`, `get-generated-plan-artifact`, `preflight-generated-plan`, `approve-generated-plan`, `apply-generated-plan`, `get-settings`, `set-variables`, `set-secret`, `delete-secret`, `get-spend-limit` and `set-spend-limit`. `push-deploy`, `set-push-deploy` and `disable-push-deploy` manage deploy on push; a new webhook secret is saved to a file only you can read. It connects an account as Connections does: `connections`, `connect-account` (with `--acknowledge-deploy-role`, as the web app asks), `connection-setup-link` (again, or a `plan-only` or `nova-apply` role update), `verify-connection` and `disconnect-connection`. A setup link holds the connection's ExternalId, so it is saved to a file only you can read and never printed; an account keeps one connection. `revise-requirements` changes a plan's budget, availability, data, public access, custom domain or model, as Change requirements does, and `custom-domain` shows the hostname's stage and DNS records. `set-secret` reads the value from standard input, never from an argument, so it stays out of shell history and process lists. `preflight-generated-plan` starts the permission check, which runs as a worker job, and waits for its result, polling every 3 seconds. The older review and dry-run commands remain. The first `start-plan` in a region other than us-east-1 runs that region's read-only discovery first, as connecting does for us-east-1. `--workload "Static website"` asks for static hosting.
- **MCP:** `davdeploy-mcp` is a stdio server. It uses `DAVDEPLOY_TOKEN`, or else the CLI's signed-in session. Its lifecycle tools match the CLI's, including connecting an account, migrating a connection to one stack, and changing a plan's requirements, with three deliberate gaps. It has no tool to approve an exact Terraform plan, so a person approves (in the web app or the CLI) before an agent can apply. It has no tool that takes a secret's value, so an agent never handles one. It has no tool to disconnect an account, so removing an account's access stays a person's decision. Setup links and migration scripts go to files only you can read, never into a tool's result. It also keeps the earlier planning, review, dry-run, Day-2 and destroy-plan tools.

- **Hosted MCP:** `https://api.davdeploy.tech/mcp` runs on the API itself. A person approves each app on the website and chooses what it may do. Its tools are a smaller set than the local server's: [ADR-017](../decisions/ADR-017-agent-access.md) lists what stays with people.

The CLI and MCP server do not mint AWS credentials. Their token is only for the davdeploy API. The API remains the authority for tenant checks, policy, exact-plan approval, and execution state. MCP intentionally has no exact-plan approval tool, so an agent cannot approve its own protected change.

The same API exposes tenant-scoped repository and cloud-connection surfaces. Fixture mode is fully local. The live GitHub adapter can read authorized repository metadata with a short-lived installation token and refuses writes. The live AWS discovery pilot proved short-lived STS role chaining for read-only inventory and cost discovery, while storing no reusable customer credential. Neither path publishes a pull request, returns credentials to the caller, or deploys infrastructure. See [governed integrations](../architecture/governed-integrations.md).

**Executed locally:** MCP request dispatch and CLI request construction are unit tested, including every lifecycle step (`tests/test_cli_mcp_lifecycle.py`), customer-plan review creation/read/submission and approved dry-run request forwarding. The REST workflow, including the approved Day-2 fixture change and customer-plan review lifecycle, remains covered by the Compose demos.

**Not executed:** an external Codex, Claude, Cursor, live GitHub write/check integration, or customer-cloud execution. Those clients can be connected later using the documented stdio/API boundary.
