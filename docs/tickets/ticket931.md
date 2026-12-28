# ticket931: connect accounts and change requirements from the CLI and MCP

PR: #931
Branch: cli-mcp-connections-requirements

## Problem / goal
The website, CLI and MCP matched on the deploy lifecycle, but some actions were website-only:
- Connecting an AWS account (create the connection, its setup link, verify it).
- Changing a plan's requirements, including a static website's custom domain, and reading the domain's status.
- On MCP, the one-stack connection migration.

A CLI-only or agent-driven customer had to open the website to start.

## Current repo state
- `lifecycle_client` covered the lifecycle and migration; MCP had no connection tools.

## Research / references used
- The website's requests in `ConnectionsPage.tsx`, `ConstraintRevision.tsx`, `CustomDomainPanel.tsx` and `OneStackMigration.tsx`.
- `AwsQuickCreateRequest` and `InfrastructurePlanConstraintUpdateRequest` in `domain.py`.

## Work planned for the PR
- `lifecycle_client` gains these functions, each sending the website's own requests:
  - `list_connections`, `connect_account`, `connection_setup_link`, `verify_connection` and `disconnect_connection`.
  - `revise_requirements` and `custom_domain_status`.
- **Setup links:** a link holds the connection's ExternalId, so it is written to a file only its owner can read and never returned.
- **Acknowledgement:** connecting requires the deploy role to be acknowledged, as the website does.
- **One connection per account:** a verified connection is returned as it is, and an unfinished one gets a fresh link instead of a second connection.
- **CLI commands:** `connections`, `connect-account`, `connection-setup-link`, `verify-connection`, `disconnect-connection`, `revise-requirements` and `custom-domain`.
- **MCP tools:** the same set, plus `migrate_connection` and `complete_connection_migration`. MCP has no disconnect tool, on purpose: removing an account's access stays a person's decision, as approving a plan and typing a secret do.
- The CLI reports a `ValueError` as a message and exit code.

## Acceptance criteria
- The CLI and MCP send the website's requests.
- No setup link appears in output.
- An account keeps one connection.

## Acceptance status
Met in tests. Live: the CLI retires the owner's discovery-only connection after deploy.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3420 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_cli_mcp_connections.py`

## Boundaries
- Team, API credentials, review comments and evidence download stay in the website.

## Follow-up work
- None.
