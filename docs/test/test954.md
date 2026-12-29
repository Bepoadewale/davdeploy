# test954

Date: 2026-12-29
Execution type: GitHub CI and mocked hosted-plan-smoke HTTP tests; AWS hosted execution pending
Customer repository: none (the smoke uses an already submitted owner plan revision)
Commit: f07ca02b
AWS account: none for current code/CI validation
AWS region: none for current code/CI validation

## Resources created

None. The smoke unit tests use a mocked API transport. The hosted request has not yet been run.

## Scope

Eight-release readiness roadmap, append-only customer CloudFormation template retention, plan-scoped permission guidance coordination, and a one-request hosted plan smoke command.

## Commands executed

- uv run --frozen --extra dev python -m pytest -q tests/test_customer_aws_connection_contract.py — 11 passed.
- The current Release 1 smoke command and mocked HTTP tests were added after that focused test run; current-head validation is pending required GitHub CI.
- The smoke accepts only `https://api.davdeploy.tech`, an authenticated submitted revision, an explicit confirmation and a caller-supplied stable idempotency key. Its test asserts that it never calls approval or apply routes and that API retries reuse the same key.
- No local test suite was run for the current code update, following the explicit project workflow in `docs/DEVELOPMENT_WORKFLOW.md`.

## Observed result

No AWS API calls, Terraform plan/apply, customer deployment or teardown were performed by this validation. GitHub CI still needs to validate the new smoke command and its mocked HTTP tests.

## Teardown

No customer workload or AWS resource was created, so no teardown was required.

## Final boundary

The hosted Terraform plan remains blocked until the current discovery-role template is published by the protected template-host workflow and the Terraform-plan GitHub environment variable points to its output. The hosted smoke itself still requires one authenticated plan request after release and the read-only environment canary.
