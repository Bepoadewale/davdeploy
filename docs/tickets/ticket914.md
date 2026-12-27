# ticket914: move an earlier three-stack connection into one stack, keeping its roles and ExternalId

PR: #914
Branch: one-stack-migration

## Problem / goal
Connections made before #884 hold their roles in three stacks (Discovery, Plan, NovaApply). Every new permission then needs its own update of the NovaApply stack, and customers on both layouts get different instructions. The goal is to move them into the one connect stack without changing the ExternalId or replacing any role.

## Current repo state
- `_deploy_role_update` names `davdeploy-NovaApply-<connection>` for `byoc_role_contract` and `davdeploy-Connect-<connection>` for `byoc_one_stack`. There was no path from one to the other.

## Research / references used
- CloudFormation resource import of `AWS::CloudFormation::Stack` (nesting an existing stack).
- The first live attempt on the owner's connection failed because the imported stack's template, parameters and tags must match the parent's declaration. Normalizing each stack first, then importing, succeeded.

## Work planned for the PR
- `connection_migration.py`: the import template (pinned to `customer-connect.yaml` by a test) and the CloudShell script.
- `POST /api/v1/cloud-connections/{id}/one-stack-migration` (no-store) and `…/complete`.
- CLI `migrate-connection` (saves the script, mode 600) and `complete-connection-migration`.

## Acceptance criteria
- The script nests the three stacks under `davdeploy-Connect-<connection>`, keeping the roles and the ExternalId.
- After completion, role updates name the connect stack.
- Only an administrator gets the script, and only for a verified three-stack connection. The script is never printed.

## Acceptance status
Met. Live on the owner's connection: the three stacks are nested, and discovery verification succeeded afterwards.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3386 passed.
- `make lint`, `make openapi-check`: passed.
- Live: `davdeploy-Connect-3964addb-…` `UPDATE_COMPLETE`, all three stacks with a `ParentId`, aws-verify `SUCCEEDED`.

## Evidence files produced
- `tests/test_connection_migration.py`
- `docs/architecture/customer-aws-connection.md` (Moving an earlier connection into one stack)

## Boundaries
- The customer runs the script once in CloudShell. A Quick Create link cannot import existing stacks.

## Follow-up work
- A web button that downloads the script.
