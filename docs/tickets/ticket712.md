# ticket712 — Locate the API policy summary failure

PR: https://github.com/Bepoadewale/davdeploy/pull/712

Branch: `fix/policy-summary-structure-diagnostics-712`

## Problem / goal

After PR #711 merged, merged-main CI and the same-commit hosted environment
canary both passed. The protected plan again failed closed while summarizing
`aws_iam_role_policy.api` on the after side. The new diagnostic reported
`policy_component=Document policy_codepoint=unavailable`, which shows the
failure is in a structural or summary-bound path rather than a character
rejected by the value allowlist. Identify the exact fixed policy component
without exposing policy values, then correct the specific safe-summary gap.

## Current repo state

- Main is `1d053b25662b897b1647f6e75440d13379a999ec`, with PR #711 merged.
- Merged-main CI run `51423217187` passed all eight checks.
- Hosted environment canary `51424607238` passed for the same main commit.
- Protected Terraform plan `51425100307` passed the account/configuration,
  OIDC, backend initialization, provider initialization, and Terraform
  validation steps. It failed closed with
  `invalid_policy_summary policy_resource=aws_iam_role_policy.api
  policy_side=after policy_field=policy policy_component=Document
  policy_codepoint=unavailable`. No saved plan was published or applied.
- PR #711's SES `@` support did not remove the failure, so the exact original
  cause remains unknown. The plan output suppresses raw policy data by design.

## Research / references used

- `scripts/summarize_terraform_plan.py`: policy parsing, safe summary bounds,
  and the current document-level fallback diagnostic.
- `tests/test_terraform_plan_summary.py`: IAM policy shape, redaction, and
  failure-suppression coverage.
- `infrastructure/terraform/serverless-control-plane/main.tf`: the API role's
  policy is assembled from fixed and feature-gated statement lists.
- [RDS-managed master-user secrets](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-secrets-manager.html):
  documents the valid `rds!cluster-...` ARN form.
- [Amazon SES identities](https://docs.aws.amazon.com/ses/latest/dg/creating-identities.html):
  SES identities can be email addresses or domains.

## Work planned for the PR

- [x] Assign fixed diagnostic components to policy document, statement,
  effect, action/resource, principal, condition, and summary-bound failures.
- [x] Report a bounded Unicode code point when a rejected character is
  identifiable; never include the raw policy value or document.
- [x] Add CI regression cases for structural diagnostics and summary bounds,
  including document
  shape and summary-size failures.
- [x] Keep fail-closed behavior, account-ID redaction, and condition-value
  suppression unchanged.
- [x] Make no AWS permission or cloud-resource changes.
- [x] Run the full GitHub CI suite on the implementation candidate; a later
  documentation-only evidence update is receiving a separate final CI run.

## Acceptance criteria

- [ ] The protected-plan summary failure reports a specific safe component
  instead of the generic `Document/unavailable` fallback.
- [x] Tests prove malformed metadata never leaks policy values and valid
  summaries still redact account IDs and suppress condition values.
- [x] All eight required CI checks pass on implementation commit
  `eaff98171699c5ed1e4724741c0a0817cbcf959b`.
- [ ] A new protected plan is attempted only after merged-main CI and a
  same-commit canary pass.

## Acceptance status

- [x] Diagnostic coverage and regression cases are present on the PR branch.
- [x] Full GitHub CI passed on implementation commit
  `eaff98171699c5ed1e4724741c0a0817cbcf959b`; a documentation-only evidence
  update followed and must pass CI before merge.
- [ ] The exact component from protected run `51425100307` remains to be
  confirmed by the next protected plan.
- [ ] No plan was saved or applied in run `51425100307`.
- [ ] No customer workload proposal, plan approval, apply, health check, or
  lifecycle run has passed.

## Tests / validation performed

- `gh run view 51423217187 --repo Bepoadewale/davdeploy`: merged-main CI passed
  all eight checks for `1d053b25662b897b1647f6e75440d13379a999ec`.
- `gh run view 51424607238 --repo Bepoadewale/davdeploy`: hosted environment
  canary passed for the same commit.
- `gh run view 51425100307 --repo Bepoadewale/davdeploy --log-failed`:
  protected plan failed closed during summary; no plan artifact was published
  and no apply occurred.
- `git diff --check`: passed.
- Full CI run `51426868403` passed all eight checks on implementation commit
  `eaff98171699c5ed1e4724741c0a0817cbcf959b`.
- The PR is marked ready for review; the next head update will run the full
  standard CI suite after this documentation-only evidence update.
- No local test suite was run. Candidate tests will run in GitHub Actions.

## Evidence files produced

- [Merged-main CI run](https://github.com/Bepoadewale/davdeploy/actions/runs/51423217187)
- [Hosted environment canary](https://github.com/Bepoadewale/davdeploy/actions/runs/51424607238)
- [Protected plan failure](https://github.com/Bepoadewale/davdeploy/actions/runs/51425100307)
- [All checks passed for the implementation candidate](https://github.com/Bepoadewale/davdeploy/actions/runs/51426868403)

## Boundaries

- Do not expose raw plan or policy values in logs, summaries, artifacts, or
  diagnostics.
- Do not change AWS permissions, role trust, or cloud resources.
- Do not save or apply a plan that fails safe summary validation.
- Do not approve or apply a customer workload.

## Follow-up work

- After this diagnostic candidate passes CI and merges, wait for merged-main
  CI, verify the account and Terraform monitor state, and run one read-only
  same-commit environment canary.
- Run one protected control-plane plan for the new merged commit and review its
  sanitized summary before any further hosted request.
- The authenticated CLI session and disposable customer onboarding remain
  prerequisites to a customer Nova workload request.
