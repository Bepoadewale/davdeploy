# ticket713 — Flatten the API role policy statement list

PR: https://github.com/Bepoadewale/davdeploy/pull/713

Branch: `fix/flatten-api-policy-statement-713`

## Problem / goal

Protected plan `51431478010` now identifies the failure as an invalid
`Statement` structure in the after-policy for `aws_iam_role_policy.api`. The
plan enables `enable_nova_plan_only_runner`, and `main.tf` places that feature's
single-statement list inside the first list passed to `concat`. Terraform
preserves that inner list, so the encoded IAM policy contains a nested list
where IAM expects each `Statement` member to be an object. Move the gated list
to its own `concat` argument without changing the statement or permissions.

## Current repo state

- Main is `3e46079a0382b6c1eda6dd3c14ffb557e1e52078`, with PR #712 merged.
- Merged-main CI run `51429668082` passed all eight checks.
- Hosted environment canary `51431006537` passed for the same main commit.
- Protected plan `51431478010` passed its account/configuration, OIDC,
  backend, provider, and Terraform validation steps, then failed closed with
  `policy_component=Statement policy_codepoint=unavailable` for
  `aws_iam_role_policy.api`, side `after`, field `policy`. No saved plan was
  published or applied.
- The plan workflow sets `TF_VAR_enable_nova_plan_only_runner=true`. In
  `infrastructure/terraform/serverless-control-plane/main.tf`, the gated
  statement at the start of the API policy is nested inside the first list
  passed to `concat`; later gated lists are separate arguments.

## Research / references used

- `infrastructure/terraform/serverless-control-plane/main.tf`: API inline
  policy assembly and the plan-only runner feature gate.
- `scripts/summarize_terraform_plan.py`: fixed `Statement` diagnostic for
  malformed statement members.
- `tests/test_terraform_plan_summary.py`: fail-closed structural diagnostics
  and suppression of raw policy values.
- [Terraform `concat` function](https://developer.hashicorp.com/terraform/language/functions/concat):
  concatenates the supplied lists, so a nested list inside one input remains
  nested.
- [IAM policy grammar](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_grammar.html):
  policy `Statement` is a statement object or an array of statement objects.

## Work planned for the PR

- [x] Split the API policy's first `concat` argument so the feature-gated
  runner statement list is passed as a separate argument.
- [x] Preserve the gated statement's action, resource, and condition exactly.
- [x] Keep all IAM permissions and AWS resources unchanged.
- [ ] Run the full GitHub CI suite on the final PR head.

## Acceptance criteria

- [ ] The policy expression produces a flat list of statement objects when
  `enable_nova_plan_only_runner` is true.
- [ ] Existing policy-summary diagnostics still redact account IDs, suppress
  condition values, and never expose raw policy values.
- [ ] All required GitHub checks pass on the final PR head.
- [ ] The next protected plan is attempted only after merged-main CI and a
  same-commit environment canary pass.

## Acceptance status

- [x] Implementation is present on the PR branch; hosted plan confirmation is
  pending.
- [ ] No plan was saved or applied in run `51431478010`.
- [ ] No customer workload proposal, plan approval, apply, health check, or
  lifecycle run has passed.

## Tests / validation performed

- `gh run view 51429668082 --repo Bepoadewale/davdeploy`: merged-main CI passed
  all eight checks for `3e46079a0382b6c1eda6dd3c14ffb557e1e52078`.
- `gh run view 51431006537 --repo Bepoadewale/davdeploy`: hosted environment
  canary passed for the same commit.
- `gh run view 51431478010 --repo Bepoadewale/davdeploy --log-failed`:
  protected plan failed closed with the `Statement` component diagnostic; no
  plan artifact was published and no apply occurred.
- Full CI run `51432605397` passed seven of eight checks. Cloud-contracts found
  a Terraform formatting issue in `main.tf`; `terraform fmt` corrected it.
  Final-head CI is pending.
- `git diff --check`: passed.
- The PR is marked ready for review. The next head update will trigger the
  standard CI suite, which is intentionally skipped for draft PRs; the
  formatting fix update has now triggered that suite.
- No local test suite was run. Candidate validation will run in GitHub Actions.

## Evidence files produced

- [Merged-main CI](https://github.com/Bepoadewale/davdeploy/actions/runs/51429668082)
- [Hosted environment canary](https://github.com/Bepoadewale/davdeploy/actions/runs/51431006537)
- [Protected plan failure](https://github.com/Bepoadewale/davdeploy/actions/runs/51431478010)

## Boundaries

- Do not change the API role's permissions or any cloud resources.
- Keep policy summaries value-free, bounded, and fail-closed.
- Do not save or apply a plan that fails policy summary validation.
- Do not approve or apply a customer workload.

## Follow-up work

- After this fix passes CI and merges, wait for merged-main CI, verify the AWS
  account and Terraform monitor state, and run one read-only same-commit
  canary.
- Run one protected control-plane plan for that merged commit. If its policy
  summary passes, inspect the sanitized plan and saved-plan manifest before
  continuing the customer workload lifecycle.
