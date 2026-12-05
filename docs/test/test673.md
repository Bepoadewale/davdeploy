# test673 — safe Terraform Lambda resource labels

Date: 2026-12-05
Execution type: Hosted control-plane planning diagnostics; no customer workload execution
Customer repository: None; no customer repository access or workload execution
Commit: `dc6bdce9f742af65b97b8e1a3e3d6efdaf36579b`
AWS account: `654654474502`
AWS region: `us-east-1`

## Resources created

No infrastructure resources were created by this implementation. Protected plan `47484070419` uploaded the normal versioned control-plane Lambda package before Terraform planning failed; no saved plan was published and no apply ran.

## Commands executed

- Read-only `aws iam simulate-principal-policy` for `davdeploy-terraform-plan-github` allowed `lambda:GetFunction` with no missing context.
- Read-only CloudTrail event history for `2026-12-05T05:29:30Z`–`05:30:25Z` contained no Lambda event; only expected absent S3 settings were reported.
- Implementation adds an allowlist for six statically declared control-plane Lambda resource addresses and tests for recognized labels, unknown labels, and raw-value suppression.
- Local test suites were intentionally not run for the active Nova hosted acceptance goal. `git diff --check` passed before the documentation heading correction; CI results are pending/failing documentation conventions at this run.

## Observed result

Protected plan `47484070419` failed during Terraform planning. Its safe summary reported `aws_explicit_access_denial`, `lambda:GetFunction`, and `aws_lambda_function`. The new allowlisted address field is intended to reveal which declared function is associated with the next plan failure without emitting raw diagnostics.

## Teardown

No teardown was required. No customer workload resources were created.

## Final boundary

No customer approval, decision, workload execution, apply, or destroy occurred. The next protected plan is read-only and will run only after PR checks and merge.
