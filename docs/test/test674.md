# test674 — safe Lambda KMS metadata preflight

Date: 2026-12-05
Execution type: Hosted control-plane plan diagnostics; no customer workload execution
Customer repository: None; no customer repository access or workload execution
Commit: pending implementation commit
AWS account: `654654474502`
AWS region: `us-east-1`

## Resources created

None. Protected plan `47487060133` uploaded its normal immutable control-plane Lambda package before Terraform planning failed; no saved plan was published and no apply ran.

## Commands executed

- Read-only IAM simulation allowed `lambda:GetFunction` and returned `implicitDeny` for `kms:Decrypt` on the Cognito custom-email code key.
- Read-only CloudTrail lookup showed no Lambda event during the protected plan interval.
- AWS key metadata identified the unaliased key created 2026-10-27 with description `DavDeploy Cognito custom-email sender code encryption`; it is referenced by Cognito `lambda_config.kms_key_id`.
- Read-only preflight code projects only code-source KMS key ARN, function KMS key ARN, and code error code from AWS CLI responses; it does not print raw responses.
- Unit regression cases cover known and unknown KMS key references, fixed labels, API failure status, and safe error categories.
- First GitHub CI run `47488527549`: docs-conventions, cloud-contracts, policy, secrets, supply-chain, and terraform-security passed. Python failed Ruff `TRY004` (`TypeError` required for invalid response type); local-e2e's demos passed but its final `make verify` failed on the same Ruff result. That correction is pushed; corrected-head CI is pending.
- No local test suites have been run.

## Observed result

Protected plan `47487060133` safely identified `lambda:GetFunction` and three control-plane Lambda resource labels. The hypothesis that a source/configuration KMS key causes the result remains unverified; this PR adds a non-blocking read-only preflight to inspect only safe key/error classifications.

## Teardown

No teardown was required. No customer workload resources were created.

## Final boundary

No customer approval, decision, workload execution, Terraform apply, or destroy occurred. Any key permission change requires separate evidence and review.
