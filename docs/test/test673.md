# test673 — safe Terraform Lambda resource labels

Date: 2026-12-05
Execution type: Hosted control-plane planning diagnostics; no customer workload execution
Customer repository: None; no customer repository access or workload execution
Commit: `7101cf38d36a5977b0caf00a94eec1870219ff82b` (implementation and documentation-fix head)
AWS account: `654654474502`
AWS region: `us-east-1`

## Resources created

No infrastructure resources were created by this implementation. Protected plan `47484070419` uploaded the normal versioned control-plane Lambda package before Terraform planning failed; no saved plan was published and no apply ran.

## Commands executed

- Read-only `aws iam simulate-principal-policy` for `davdeploy-terraform-plan-github` allowed `lambda:GetFunction` with no missing context.
- Read-only CloudTrail event history for `2026-12-05T05:29:30Z`–`05:30:25Z` contained no Lambda event; only expected absent S3 settings were reported.
- Implementation adds an allowlist for six statically declared control-plane Lambda resource addresses and tests for recognized labels, unknown labels, and raw-value suppression.
- `git diff --check`: passed.
- Local test suites were intentionally not run for the active Nova hosted acceptance goal.
- GitHub Actions run `47485470462` passed all eight PR checks on the commit above. The Python job ran `make lint && make test && .venv/bin/pip-audit`: Ruff passed, 2,357 tests passed with one Starlette deprecation warning, no known vulnerabilities were found, and the private `davdeploy` package was unavailable on PyPI for audit. The cloud-contracts job ran `make terraform-validate && make kubernetes-render`, Terraform/TFLint validation, and hosted integration successfully.
- Earlier run `47484908142` failed `docs-conventions` because the ticket headings did not match repository conventions; that documentation issue is fixed on the commit above.

## Observed result

Protected plan `47484070419` failed during Terraform planning. Its safe summary reported `aws_explicit_access_denial`, `lambda:GetFunction`, and `aws_lambda_function`. The new allowlisted address field is intended to reveal which declared function is associated with the next plan failure without emitting raw diagnostics.

## Teardown

No teardown was required. No customer workload resources were created.

## Final boundary

No customer approval, decision, workload execution, apply, or destroy occurred. The next protected plan is read-only and will run only after PR checks and merge.
