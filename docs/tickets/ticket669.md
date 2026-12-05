# ticket669 — classify protected Terraform plan failures safely

PR: https://github.com/Bepoadewale/davdeploy/pull/669
Branch: `fix/terraform-plan-safe-diagnostics`

## Problem / goal

Make the protected serverless control-plane plan workflow report a useful, fixed diagnostic category when `terraform plan` fails, without exposing raw Terraform/provider output, resource values, credentials, or state data.

## Current repo state

PR #668 merged as `d6412eb99fb0a60833464a816e909dda2b1bd530`. Final PR-head and merged-main CI passed. Its protected v116 Terraform plan run `47473288105` failed during `terraform plan`; the workflow intentionally suppressed raw stdout/stderr, leaving only a generic message. No apply ran. Read-only CloudTrail showed normal refresh calls and expected absent optional S3 configuration events, with no authorization denial. The specific Terraform failure remains unknown.

## Research / references used

- `.github/workflows/terraform-plan.yml`, step `Initialize and create saved plan`.
- `scripts/summarize_terraform_plan.py` demonstrates the repository's fail-closed summary approach.
- Failed workflow `47473288105`; sanitized CloudTrail event review around 2026-12-05 03:27 UTC.

## Work planned for the PR

- Add a deterministic allowlist classifier for common Terraform/AWS failure families.
- Capture the failing plan's stderr only in the ephemeral runner filesystem, print only fixed category labels, and remove the file on exit.
- Add unit coverage proving representative families classify correctly and raw diagnostic text, including secret-like markers, never appears in output.
- Run required GitHub CI; do not run local test suites or another customer hosted request in this PR.
- After merge, rerun the protected control-plane plan on the exact main SHA. Review its full action summary before any apply.

## Acceptance criteria

- [x] Protected plan failures emit only fixed, allowlisted category names plus an explicit unknown category.
- [x] The diagnostic file is kept in the ephemeral runner filesystem, never uploaded, and removed by an exit trap on success or failure.
- [x] Regression coverage classifies representative failures and verifies diagnostic text, an account ID, and a secret marker are absent from output.
- [ ] PR-head and merged-main CI pass; exact run IDs and outcomes are recorded.
- [ ] A subsequent protected plan yields an inspectable result or actionable safe category; no apply starts unless the plan is successful and reviewed.

## Acceptance status

Implementation and regression coverage are committed. `git diff --check` passed. GitHub CI is pending on the implementation head. No local test suites were run.

## Tests / validation performed

- Local test suites: intentionally not run for the active Nova hosted acceptance goal.
- `git diff --check` and `git diff --cached --check`: passed.
- Bootstrap CI `47474054951` identified that this ticket lacked the required repository ticket headings; corrected in the follow-up evidence commit.
- Final-head CI and merged-main CI: pending.

## Evidence files produced

- `docs/tickets/ticket669.md`
- `docs/test/test669.md`
- Private incident and goal ledger: `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`

## Boundaries

No customer hosted request, approval, workload execution, Terraform apply, or destroy is part of this diagnostic change. The Terraform plan workflow may read existing control-plane state and create encrypted release/plan artifacts only through its existing protected path.

## Follow-up work

After CI and merge, run the protected plan for the exact merged SHA and record the safe diagnostic category if it fails. If it succeeds, inspect exact action counts and scope, then use the established exact-saved-plan apply path only if the plan is complete and safe.
