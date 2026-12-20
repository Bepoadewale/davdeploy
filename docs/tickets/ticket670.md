# ticket670 — refine safe Terraform authorization diagnostics

PR: https://github.com/Bepoadewale/davdeploy/pull/670
Branch: `fix/terraform-auth-safe-diagnostics`

## Problem / goal

The protected v117 Terraform plan emits the fixed category `aws_authorization_failure`, but the exact CloudTrail interval contains no failed authorization event. Improve diagnostics so the next protected plan can distinguish explicit AWS authorization codes from generic authorization wording and, when present, emit only an allowlisted AWS service/action pair. Never expose raw Terraform/provider diagnostic text.

## Current repo state

PR #669 merged as `84e9cdd8450f3e39ba34b278cd687222179cbdf4`; final PR-head CI `47475257991` and merged-main CI are recorded in the private ledger. Protected plan `47476502219` failed during Terraform planning and logged only `aws_authorization_failure`. CloudTrail for 2026-12-05 04:03:20–04:04:20 UTC showed normal refresh calls and expected absent optional S3 settings, with no failed authorization event. No apply ran and no saved plan was published.

## Research / references used

- `scripts/summarize_terraform_failure.py` and `.github/workflows/terraform-plan.yml` from PR #669.
- Protected plan run `47476502219`; read-only CloudTrail lookup for the exact workflow interval.
- The classifier currently emits fixed categories and does not include error text, resource addresses, or values.

## Work planned for the PR

- Separate explicit AWS denial codes from generic authorization wording using fixed category labels.
- Parse only recognized service/action pairs from a fixed allowlist; ignore unknown service/action text.
- Ensure raw identifiers, provider messages, resource values, credentials, and state content remain suppressed.
- Add regression coverage for explicit AWS denial, generic authorization wording, allowlisted/unknown actions, and secret/account-marker suppression.
- Run required GitHub CI only; no local test suites and no customer hosted request.
- After merge, run one protected control-plane plan on the exact merged SHA and inspect its safe output.

## Acceptance criteria

- [x] Explicit AWS denial and generic authorization wording produce distinct fixed categories.
- [x] Only allowlisted AWS service/action identifiers can appear in summaries.
- [x] Regression coverage proves raw diagnostics and private markers never appear.
- [ ] PR-head and merged-main CI pass; exact commands and run IDs are recorded. PR-head run `47477325140` passed all eight jobs; merged-main CI remains pending.
- [ ] A new protected plan either succeeds or yields a more actionable safe category; no apply occurs without reviewing a successful plan.

## Acceptance status

Investigation identified that the v117 failure category was too broad to locate an operation. Refined fixed categories, an allowlist for AWS service/action pairs, and regression coverage are implemented. PR-head CI `47477325140` passed; merged-main CI and another protected plan remain pending. No local tests or customer workload requests have run for this PR.

## Tests / validation performed

- Local test suites: intentionally not run for the active Nova hosted acceptance goal.
- `git diff --check` and `git diff --cached --check`: passed.
- GitHub Actions CI: final implementation head `47477325140` passed all eight jobs. `pip-audit` found no known vulnerabilities but could not audit the private `davdeploy` package, which is not on PyPI. Merged-main CI is pending.

## Evidence files produced

- `docs/tickets/ticket670.md`
- `docs/test/test670.md`
- Private incident and goal ledger: `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`

## Boundaries

No customer hosted request, decision, approval, workload execution, Terraform apply, or destroy is part of this diagnostic change. Only the existing protected control-plane plan may be run after merge.

## Follow-up work

After CI and merge, execute one protected plan on the exact merged SHA. Review its safe category or complete action summary. Continue to the exact saved-plan apply only if the plan succeeds and its scope is reviewed.
