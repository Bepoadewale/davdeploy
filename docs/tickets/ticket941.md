# ticket941: bring the docs up to date with 28 December

PR: #941
Branch: docs-sweep-dec28

## Problem / goal
Several living documents still described the product as of 27 December or earlier.

## Current repo state
- **Backlog:** listed done work as open: app settings and secrets, operating a live service, connection migration, `eu-west-1`, and client certification.
- **Project status:** gave PR #898 as `main`.
- **Customer beta:** said only `us-east-1` was supported, and listed secrets and service metrics as unavailable.
- **Architecture docs:** the agent-interfaces table predated CLI and MCP parity, and the deploy-role doc gave profile v34.

## Research / references used
- `docs/IMPLEMENTATION_STATUS.md`, `regions.py`, `nova_apply_access.py` and `cli.py`.

## Work planned for the PR
- `CODEX_BACKLOG.md`: done items removed and listed under "Done"; regions reworded. Added items for user sign-in and two databases, and for batching IAM simulations.
- `PROJECT_STATUS.md` and `README.md`: current `main`, regions, and what the planner refuses.
- `docs/CUSTOMER_BETA.md`: regions, and the boundary as it is now.
- **Architecture:**
  - `operations.md` gets a section on failed deploys and packaging.
  - `app-settings.md` explains the health-check failure message.
  - `customer-aws-connection.md` covers the permission check job and profile v37.
  - `agent-interfaces.md` matches CLI and MCP parity.
- `agent-client-strategy.md`: the CLI's preflight waits for the job.
- `IMPLEMENTATION_STATUS.md`: `ccc6a1b3` was retired, and #937 removed the need for the DynamoDB fixture branch.

## Acceptance criteria
- No living document contradicts the implementation status of 28 December.

## Acceptance status
Met.

## Tests / validation performed
- `.venv/bin/python scripts/check_doc_conventions.py`: passed.

## Evidence files produced
- The documents listed above.

## Boundaries
- Documentation only. Dated historical records (`docs/status/`, older status sections) are left as they were.

## Follow-up work
- None.
