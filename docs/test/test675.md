# test675 — safe Lambda preflight error categories

Date: 2026-12-05
Execution type: Hosted control-plane plan diagnostics; no customer workload execution
Customer repository: None; no customer repository access or workload execution
Commit: pending implementation commit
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
- No local test suites have been run. GitHub-hosted validation is pending.

## Observed result

The KMS-key hypothesis is unconfirmed. The next diagnostic classifies CLI errors and the assumed plan role with fixed labels only, to distinguish an AWS access denial from a role mismatch.

## Teardown

No teardown was required. No customer workload resources were created.

## Final boundary

No customer approval, decision, workload execution, Terraform apply, or destroy occurred. No IAM permission change is part of this PR.
