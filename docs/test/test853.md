# test853 — feat(nova): Amazon Bedrock model access for a serverless API

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `d52572a00d30a7785b5731de9e967a654c9c9c96` (merge of `feat/serverless-model-access` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`, `us-west-2`

This report was written after the merge from PR #853's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 3118 passed. 11 are new in `tests/test_serverless_model_access.py`. They cover:
  - the exact grant and variable, and no grant without model access;
  - the plan IAM check and workload-boundary containment;
  - catalogue-only models and US regions only;
  - setting and removing the constraint for serverless plans only.
- `make lint`, `pyright`, `make openapi-check` (after `make openapi-update`) and `scripts/terraform-validate.sh` are clean.

## Observed result

- `aws bedrock list-inference-profiles`: `us.amazon.nova-2-lite-v1:0` routes to us-east-1, us-east-2 and us-west-2.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted deploy with a model follows the template publish and stack update.
