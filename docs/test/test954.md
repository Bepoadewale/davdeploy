# PR 954 validation

## Scope

Eight-release readiness roadmap, append-only customer CloudFormation template retention, plan-scoped permission guidance coordination, and a one-request hosted plan smoke command.

## Validation

- uv run --frozen --extra dev python -m pytest -q tests/test_customer_aws_connection_contract.py — 11 passed.
- The current Release 1 smoke command and mocked HTTP tests were added after that focused test run; current-head validation is pending required GitHub CI.
- The smoke accepts only `https://api.davdeploy.tech`, an authenticated submitted revision, an explicit confirmation and a caller-supplied stable idempotency key. Its test asserts that it never calls approval or apply routes and that API retries reuse the same key.
- No local test suite was run for the current code update, following the explicit project workflow in `docs/DEVELOPMENT_WORKFLOW.md`.

## Execution boundary

No AWS API calls, Terraform plan/apply, customer deployment or teardown were performed by this validation. GitHub CI still needs to validate the new smoke command and its mocked HTTP tests.

## Limitations and follow-up

The hosted Terraform plan remains blocked until the current discovery-role template is published by the protected template-host workflow and the Terraform-plan GitHub environment variable points to its output. The hosted smoke itself still requires one authenticated plan request after release and the read-only environment canary.
