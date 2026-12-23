# ticket710 — Accept valid exclamation marks in IAM resource summaries

PR: https://github.com/Bepoadewale/davdeploy/pull/710

Branch: `fix/terraform-policy-summary-arn-char-710`

## Problem / goal

The first protected control-plane plan for merged Nova blueprint candidate #678
failed closed while summarizing an existing IAM policy. The plan could not be
published, so it was not reviewed or applied. The value-free diagnosis was
`invalid_policy_summary` for `aws_iam_role_policy.api` on the prior policy.
Read-only inspection of the remote state confirmed that the ARN is for the
RDS-managed master-user secret and contains the documented `rds!cluster` name
form. The summary allowlist does not currently accept that literal character.

Permit that character in summarized IAM policy values and add regression
coverage. Preserve the existing fail-closed behavior, account-ID redaction,
and suppression of policy condition values. Do not change AWS permissions or
the policy itself.

## Current repo state

- `main` is `165a683e3397c82bf1c0228c6c4e07f23de12f3a`, containing merged PR #678.
- The same-commit hosted environment canary passed in run
  `51403064872`.
- Protected control-plane plan run `51403792452` passed configuration, OIDC,
  account, KMS preflight, package build, Terraform init, and validation. The
  Terraform plan summary then failed closed with
  `policy_resource=aws_iam_role_policy.api`, `policy_side=before`,
  `policy_field=policy`; no saved plan was published and no apply occurred.
- Inspection of the remote state was read-only and emitted only the failing
  policy address and character category, not policy values. The existing
  Secrets Manager policy resource is accepted by AWS but rejected by the local
  summary character allowlist.

## Research / references

- `scripts/summarize_terraform_plan.py`: `SAFE_POLICY_VALUE` and
  `_policy_values` constrain the resource strings shown in policy summaries.
- `tests/test_terraform_plan_summary.py`: existing IAM summary tests cover
  account-ID redaction and policy-value suppression.
- [RDS managed master-user secrets](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-secrets-manager.html):
  AWS shows `rds!cluster-...` in an RDS-managed secret ARN example.

## Implementation

- Extended the safe IAM policy-value allowlist to accept a literal `!`, with a
  code comment explaining the RDS-generated ARN form.
- Extended the IAM summary regression test with an `rds!cluster` ARN. The same
  test verifies account-ID redaction and that condition values are not emitted.
- No IAM permissions, cloud resources, or Terraform policy contents changed.

## Acceptance criteria

- [ ] An RDS-managed Secrets Manager resource ARN containing `!` is summarized
  without failing the plan summary.
- [ ] Existing account-ID redaction and condition-value suppression remain
  covered by passing CI.
- [ ] Required GitHub checks pass for the final PR head.
- [ ] A new protected plan is attempted only for a new merged commit and after
  a successful same-commit environment canary.

## Validation performed

- Read-only hosted environment canary: passed, run `51403064872`.
- Protected control-plane plan: failed closed before publishing a plan, run
  `51403792452`; this is the evidence motivating the fix.
- Candidate implementation and regression coverage are committed; GitHub CI is
  pending.
- Initial PR event run `51406193859` skipped all eight jobs because the branch
  update was emitted while the PR was still a draft. No candidate validation
  ran in that attempt. The PR is now ready; the next branch update will trigger
  the required full check run.
- No local test suite was run, following the active Nova hosted-acceptance
  preference.

## Evidence files

- Hosted environment canary run:
  https://github.com/Bepoadewale/davdeploy/actions/runs/51403064872
- Failed protected plan run:
  https://github.com/Bepoadewale/davdeploy/actions/runs/51403792452

## Boundaries and unverified behavior

- No IAM policy, Terraform state, or AWS resource was changed.
- No saved plan was published or applied.
- The eventual control-plane plan, customer proposal, customer plan, approval,
  apply, health check, and lifecycle behavior remain unverified.
- No customer workload or customer data was created or changed.
