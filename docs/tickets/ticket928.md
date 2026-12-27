# ticket928: record eu-west-1, CLI and MCP certification and live operations

PR: #928
Branch: eu-west-1-client-certification

## Problem / goal
Record what was certified live on 27 December: the blueprints in `eu-west-1`, the CLI and MCP clients, and operating a live service (operations view, alarms, rollback, one-stack migration). Record also what stays open.

## Current repo state
- The README and implementation status said the CLI and MCP were not certified, and that eu-west-1 results would be recorded per blueprint.

## Research / references used
- The certification run logs, and PRs #908–#927.

## Work planned for the PR
- A new implementation status section, plus the README's client and region lines.

## Acceptance criteria
- Each claimed blueprint reached `APPLIED_HEALTHY` and `DESTROYED_VERIFIED` in eu-west-1. Exclusions and open items are named.

## Acceptance status
Met.

## Tests / validation performed
- `.venv/bin/python scripts/check_doc_conventions.py`: passed.
- After the runs, eu-west-1 held no RDS clusters, ECS services, DavDeploy Lambda functions, EKS clusters, EC2 instances or caches.

## Evidence files produced
- `docs/IMPLEMENTATION_STATUS.md`

## Boundaries
- Documentation only.

## Follow-up work
- Listed in the section's Open list.
