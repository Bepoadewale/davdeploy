# test675 — safe Lambda preflight error categories

Date: 2026-12-05
Execution type: Hosted control-plane plan diagnostics; no customer workload execution
Customer repository: None; no customer repository access or workload execution
Commit: `9b6241719d66336da094f4e3f402b0d0f1751911` (implementation head)
AWS account: `654654474502`
AWS region: `us-east-1`

## Resources created

None by this PR. Protected plan `47490797618` uploaded the normal immutable control-plane Lambda package, but did not publish a saved Terraform plan or apply changes.

## Commands executed

- Protected plan `47490797618` safe preflight output reported all six `get-function` calls unavailable; safe Terraform summary reported explicit denial for `lambda:GetFunction` on three declared resource labels.
- Read-only IAM simulation allows `lambda:GetFunction`; no KMS metadata was returned by the preflight.
- The preflight captures CLI stderr in an ephemeral, EXIT-cleaned file and maps only known AWS error codes to fixed labels.
- It classifies the caller ARN as `expected_plan_role` or `unexpected_role` without printing the ARN.
- Regression tests cover `AccessDeniedException`, not-found, unknown errors, expected/unexpected roles, and output suppression.
- Implementation-head GitHub Actions run `47491528891` passed all eight PR checks. The final evidence-head `c86da4c536e003f12663cb78d002cddb003a04cd` also passed all eight in `47492150593`. Python ran `make lint && make test && .venv/bin/pip-audit`: Ruff passed, 2,364 tests passed with one Starlette deprecation warning, no known vulnerabilities, and the private `davdeploy` package could not be audited because it is not on PyPI. Cloud-contracts and GitHub-hosted integration passed.
- No local test suites have been run.

## Observed result

The KMS-key hypothesis is unconfirmed. The next diagnostic classifies CLI errors and the assumed plan role with fixed labels only, to distinguish an AWS access denial from a role mismatch.

## Teardown

No teardown was required. No customer workload resources were created.

## Final boundary

No customer approval, decision, workload execution, Terraform apply, or destroy occurred. No IAM permission change is part of this PR.
