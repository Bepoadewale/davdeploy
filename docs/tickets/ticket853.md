# ticket853: Amazon Bedrock model access for a serverless API

PR: https://github.com/Bepoadewale/davdeploy/pull/853
Branch: `feat/serverless-model-access`

## Problem / goal
A serverless API that calls a foundation model could not be deployed: no blueprint granted model invocation, and the workload boundary forbade it. Customers must be able to choose a model and get exactly that permission without an operator.

## Current repo state
- `_runtime_policy` grants logs, S3, the database and SQS only.
- `build_nova_workload_boundary_policy` has no Bedrock actions.
- The hosted planner does not infer an AI capability for a prompt that names Amazon Bedrock (probe revision a8bc0703: `aws-lambda-api`, capabilities `file_storage`, `jobs`, `nosql_data`).

## Research / references used
- `aws bedrock list-inference-profiles`: each US Amazon Nova system profile routes to us-east-1, us-east-2 and us-west-2.
- Bedrock authorizes a cross-region profile request on the profile ARN and on the foundation model in the serving region. Amazon models need no model-access request.

## Work planned for the PR
- `nova_model_access`: a catalogue of four US Amazon Nova inference profiles, validation, and the exact grant (the profile plus each destination's model).
- The `model_access` constraint (serverless API plans only; "" removes it) is stored in `target.model_access`.
- The serverless blueprint adds the grant and `BEDROCK_MODEL_ID`, plus a limitation that token use is not in the estimate.
- The workload boundary allows `bedrock:InvokeModel*` on Amazon Nova profiles and models only. The template is re-rendered, the role profile is now v22, and the live v21 apply and v8 discovery keys are retained.

## Acceptance criteria
- The chosen model, and nothing else, is grantable. The grant passes the plan IAM checks and stays inside the boundary.
- Plans without model access are unchanged.

## Acceptance status
Met locally. Hosted certification follows.

## Tests / validation performed
- `tests/test_serverless_model_access.py` (11 tests).
- Full suite: 3118 passed. `make lint`, `pyright`, `make openapi-check` (after update) and `scripts/terraform-validate.sh` are clean.

## Evidence files produced
None.

## Boundaries
- Amazon Nova only: Anthropic and other providers need a per-account use-case form, so they are not self-serve.
- US regions only (the US profiles). No Bedrock resources are created, so the apply scope is unchanged.

## Follow-up work
- Publish the template and update the connection's stack.
- Hosted deploy, update and teardown of a Bedrock-backed fitness-backend API.
- A frontend model picker.
