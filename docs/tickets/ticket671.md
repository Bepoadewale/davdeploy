# ticket671 — report safe Terraform resource types on plan failure

PR: https://github.com/Bepoadewale/davdeploy/pull/671
Branch: `fix/terraform-resource-safe-diagnostics`

## Problem / goal

The protected v118 plan reports `aws_explicit_access_denial` but no allowlisted AWS service/action pair. CloudTrail has no failed authorization call in the matching interval. Report only known Terraform resource types present in the diagnostic so a protected plan failure can be tied to a concrete resource class without exposing raw error text, names, values, credentials, or state.

## Current repo state

PR #670 merged as `0959495ca815ddfb08dd0f88787f1ba993fe77e1`; its final PR-head CI passed. Protected plan `47479172228` failed during `terraform plan`, before saved-plan publication; no apply ran. Its sanitized log contained `aws_explicit_access_denial` and no `aws_actions` field. CloudTrail for 2026-12-05 04:32:30–04:33:30 UTC showed expected absent S3 website/lifecycle configurations and no authorization failure.

## Research / references used

- `scripts/summarize_terraform_failure.py` and `.github/workflows/terraform-plan.yml`.
- Protected plan run `47479172228` and read-only CloudTrail for its exact interval.
- Terraform resource declarations in `infrastructure/terraform/serverless-control-plane`.

## Work planned for the PR

- Add a fixed allowlist of resource types declared in the serverless control-plane Terraform root.
- Extract and report only allowlisted resource type tokens found in diagnostics.
- Keep raw identifiers, resource addresses, values, credentials, and state data suppressed.
- Add regression coverage for known/unknown resource types and for suppression of values and account/secret markers.
- Run required GitHub CI only; do not run local test suites or another customer hosted request.
- After merge, run one protected plan on the exact merged SHA and inspect its safe result.

## Acceptance criteria

- [x] Only resource types from the reviewed fixed allowlist can appear in diagnostics.
- [x] Resource addresses, names, IDs, values, credentials, and raw provider text remain suppressed.
- [x] Regression coverage proves known types appear while unknown types and private markers do not.
- [ ] PR-head and merged-main CI pass; exact run IDs and commands are recorded. PR-head run `47479902279` passed all eight jobs; merged-main CI remains pending.
- [ ] A new protected plan yields a safe resource type or completes successfully; no apply unless a successful plan is reviewed.

## Acceptance status

The v118 safe diagnostic narrowed the failure to an explicit AWS denial but did not emit a recognized service/action. The fixed Terraform resource-type allowlist and no-leak regression coverage are implemented. PR-head CI `47479902279` passed; merged-main CI and another protected plan remain pending. No local tests or customer workload requests have run for this PR.

## Tests / validation performed

- Local test suites: intentionally not run for the active Nova hosted acceptance goal.
- `git diff --check` and `git diff --cached --check`: passed.
- GitHub Actions CI: final implementation head `47479902279` passed all eight jobs. Merged-main CI is pending.

## Evidence files produced

- `docs/tickets/ticket671.md`
- `docs/test/test671.md`
- Private incident and goal ledger: `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`

## Boundaries

No customer hosted request, decision, approval, workload execution, Terraform apply, or destroy is part of this diagnostic change. Only the existing protected control-plane plan may run after merge.

## Follow-up work

After CI and merge, run one protected control-plane plan on the exact merged SHA. Review its safe resource type or complete action summary; use exact saved-plan apply only after a successful plan is fully reviewed.
