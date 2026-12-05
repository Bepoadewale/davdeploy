# test673 — safe Terraform Lambda resource labels

Date: 2026-12-05
Execution type: Hosted control-plane planning diagnostics; no customer workload execution
AWS account: `654654474502`
AWS region: `us-east-1`

## Resources created

No infrastructure resources were created by this implementation. Protected plan `47484070419` uploaded the normal versioned control-plane Lambda package before Terraform planning failed; no saved plan was published and no apply ran.

## Commands and outcomes

- Read-only `aws iam simulate-principal-policy` for `davdeploy-terraform-plan-github` allowed `lambda:GetFunction` with no missing context.
- Read-only CloudTrail event history for `2026-12-05T05:29:30Z`–`05:30:25Z` contained no Lambda event; only expected absent S3 settings were reported.
- Implementation adds an allowlist for six statically declared control-plane Lambda resource addresses and tests for recognized labels, unknown labels, and raw-value suppression.
- Local test suites are intentionally not run for the active Nova hosted acceptance goal. `git diff --check` and GitHub Actions outcomes will be recorded before merge.

## Observed result

Protected plan `47484070419` failed with the safe summary `aws_explicit_access_denial`, `lambda:GetFunction`, and `aws_lambda_function`. The new allowlisted address field is intended to reveal which declared function is associated with the next plan failure without emitting raw diagnostics.

## Teardown and boundary

No teardown was required. No customer approval, decision, workload execution, apply, or destroy occurred. The next protected plan is read-only and will run only after PR checks and merge.
