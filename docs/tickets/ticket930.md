# ticket930: record the DynamoDB serverless certification in eu-west-1

PR: #930
Branch: eu-west-1-dynamodb-certified

## Problem / goal
Every blueprint except GPU is to be certified in `eu-west-1`. `serverless-api-data-async-v1` (DynamoDB) had not run there.

## Current repo state
- The implementation status listed the DynamoDB variant as not run.

## Research / references used
- The run log and the plan-only probe on fitness-backend `fixture/serverless-dynamodb`.

## Work planned for the PR
- Add its row to the eu-west-1 table and update the README line.

## Acceptance criteria
- `APPLIED_HEALTHY`, then `DESTROYED_VERIFIED`, in eu-west-1.

## Acceptance status
Met.

## Tests / validation performed
- `.venv/bin/python scripts/check_doc_conventions.py`: passed.
- After teardown, eu-west-1 had no DavDeploy Lambda functions and no DynamoDB tables.

## Evidence files produced
- `docs/IMPLEMENTATION_STATUS.md`

## Boundaries
- Documentation only.

## Follow-up work
- The planner reads a container-only database driver as the Lambda's database. It should weigh the handler's own dependencies.
