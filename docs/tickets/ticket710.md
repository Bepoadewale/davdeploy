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
  RDS-generated master secret ARN uses the AWS-documented `rds!cluster` form,
  which the local summary character allowlist rejects.

## Research / references used

- `scripts/summarize_terraform_plan.py`: `SAFE_POLICY_VALUE` and
  `_policy_values` constrain the resource strings shown in policy summaries.
- `tests/test_terraform_plan_summary.py`: existing IAM summary tests cover
  account-ID redaction and policy-value suppression.
- [RDS managed master-user secrets](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-secrets-manager.html):
  AWS shows `rds!cluster-...` in an RDS-managed secret ARN example.

## Work planned for the PR

- [x] Extend the safe IAM policy-value allowlist to accept a literal `!`, with
  a code comment explaining the RDS-generated ARN form.
- [x] Extend the IAM summary regression test with an `rds!cluster` ARN. The
  same test verifies account-ID redaction and suppresses condition values.
- [x] Keep IAM permissions, cloud resources, and Terraform policy contents
  unchanged.
- [x] Record the completed required GitHub CI results for the implementation
  candidate in runs `51408373437` and `51410220141` (all eight checks passed).

## Acceptance criteria

- [x] An RDS-managed Secrets Manager resource ARN containing `!` is summarized
  without failing the plan summary.
- [x] Existing account-ID redaction and condition-value suppression remain
  covered by passing CI.
- [x] Required GitHub checks passed for implementation/evidence commit
  `3dd99c97ffbb2bc62ccca7051b709957ee648a99` in run `51410220141`.
- [ ] A new protected plan is attempted only for a new merged commit and after
  a successful same-commit environment canary.

## Acceptance status

- [x] The RDS-managed `rds!cluster` ARN is accepted by the summary regression
  test; this test passed in CI run `51406535159`.
- [x] The same regression test verifies account-ID redaction and condition
  value suppression; it passed in CI run `51406535159`.
- [x] All eight required PR checks passed for implementation/evidence commit
  `349cc829747552038c613a2976a270711f98af61` in run `51408373437`.
- [x] All eight required PR checks passed for the subsequent ticket/evidence
  commit `3dd99c97ffbb2bc62ccca7051b709957ee648a99` in run `51410220141`.
- [ ] A new protected plan is attempted only on a new merged commit after its
  same-commit canary passes.

## Tests / validation performed

- Read-only hosted environment canary: passed, run `51403064872`.
- Protected control-plane plan: failed closed before publishing a plan, run
  `51403792452`; this is the evidence motivating the fix.
- Initial PR event run `51406193859` skipped all eight jobs because the branch
  update was emitted while the PR was still a draft. No candidate validation
  ran in that attempt.
- Full candidate run `51406535159`: Ruff, complexity, and 2,561 tests passed;
  one existing convention-check test failed because this ticket lacked the
  exact required section markers. The separate docs-conventions job and
  fresh-runner local-e2e job failed for that same missing-marker issue. The
  documentation has now been updated to include every required marker; CI
  reran successfully in run `51408373437`.
- The following full run `51410220141` passed all eight checks on
  `3dd99c97ffbb2bc62ccca7051b709957ee648a99`, including
  `make lint && make test && make audit`, fresh-runner `local-e2e`, docs
  conventions, cloud contracts, policy, Terraform security, secrets, and
  supply-chain checks.
- No local test suite was run, following the active Nova hosted-acceptance
  preference.

## Evidence files produced

- Hosted environment canary run:
  https://github.com/Bepoadewale/davdeploy/actions/runs/51403064872
- Failed protected plan run:
  https://github.com/Bepoadewale/davdeploy/actions/runs/51403792452
- First executed candidate CI run, before the required-heading correction:
  https://github.com/Bepoadewale/davdeploy/actions/runs/51406535159
- Successful all-checks run for the implementation head:
  https://github.com/Bepoadewale/davdeploy/actions/runs/51408373437
- Successful final-head run before this ticket update:
  https://github.com/Bepoadewale/davdeploy/actions/runs/51410220141

## Boundaries

- No IAM policy, Terraform state, or AWS resource was changed.
- No saved plan was published or applied.
- No customer workload or customer data was created or changed.

## Follow-up work

- Confirm the latest PR head's check suite is green before merging.
- Merge through the PR after review and checks pass.
- Wait for merged-main CI, then run the same-commit hosted canary and one new
  protected control-plane plan. Review the exact plan before using the protected
  apply workflow.
- After the control-plane release, authenticate the CLI, onboard the disposable
  customer, and continue from proposal generation. Customer plan, approval,
  apply, health, and lifecycle behavior remain unverified.
