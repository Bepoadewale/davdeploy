# ticket947: a serverless API with PostgreSQL and a DynamoDB table

PR: #947
Branch: two-databases

## Problem / goal
The planner refused a serverless service that needs both a relational database and a key-value store ("one database, PostgreSQL or DynamoDB, not both"). Build both in one service.

## Current repo state
- `capability_gap` refused both databases.
- The serverless blueprint compiled either the Aurora cluster or the DynamoDB table.
- The apply session policy refused a relational plan that changed a table. The relational policy was 2,043 bytes, near the 2,048-byte STS limit.

## Research / references used
- STS inline session policy limit: 2,048 bytes packed.
- IAM ARN wildcards: `*` matches across `:` and `/`.

## Work planned for the PR
- **Planner:** `blueprint_capabilities` lets a serverless API have both databases.
- **Blueprint:** `serverless-api-postgres-async-v1` adds the DynamoDB table as `items` when `nosql_data` is required. That brings `DYNAMODB_TABLE_NAME`, table access in the function's policy, and a second database health check, which the app answers at `/items`. The selection prompt (v10) describes the table.
- **Deploy session policy:** `BlueprintApplyScope.relational_table`, set only from the trusted proposal, admits the table. To fit the limit, one tenant pattern, `arn:aws:*:<region>:<account>:*davdeploy-<suffix>-*`, names the tenant's regional resources: 1,808 bytes. The permission check expands that pattern back into each service's own probe ARN.
- **Plan session policy:** when still over the limit, it groups one service's several tenant-prefixed ARNs into a prefix pattern: 1,867 bytes.
- **Fixture:** fitness-backend branch `fixture/serverless-two-databases` serves `/records` from PostgreSQL and `/items` from the table.

## Acceptance criteria
- The planner offers the service, both session policies fit STS, and a live deploy is healthy with both health checks, then torn down.

## Acceptance status
Met in tests; live certification follows the deploy.

## Tests / validation performed
- Full suite and `make lint`.

## Evidence files produced
- Tests in `test_nova_blueprints.py`, `test_nova_apply_access.py`, `test_nova_health_probes.py` and `test_blueprint_capabilities.py`.

## Boundaries
- No AWS calls in tests.

## Follow-up work
- Live certification in eu-west-1.
