# test842 — fix: trusted blueprint scope for worker, cache and partial teardowns; container add-ons are one service

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `8b8b964971f8acca28d1268c225805a8e65e665b` (merge of `fix/container-addons-not-multi-service` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #842's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `pytest -q`: 3062 passed, including runner and control-plane scope equality for every container variant and a partial teardown.
- `make lint`: passed.
- `pyright`: 0 errors.
- `openapi-check`: passed.

## Observed result

- Plan build `0b4269ce-…` result manifest: the Lambda/RDS session for the container proposal (5 deletes).
- Plan creation for the worker + cache prompt: 409 "no viable architecture … managed application profile cannot satisfy the requested workload shape".

## Teardown

- **The runner chose a different scope from the control plane.** The runner took the apply scope only from the plan's changes. A teardown of a partly deleted container + PostgreSQL deployment therefore got the serverless scope, and the control plane refused the result: "Nova result manifest differs from verified run evidence". Both sides now start from one function of the trusted proposal, `proposal_blueprint_flags`.
- `pytest -q`: 3062 passed, including runner and control-plane scope equality for every container variant and a partial teardown.
- Plan build `0b4269ce-…` result manifest: the Lambda/RDS session for the container proposal (5 deletes).
- The hosted teardown and worker + cache cycle follow the deploy.

## Final boundary

- The hosted teardown and worker + cache cycle follow the deploy.
