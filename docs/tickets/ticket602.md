# ticket602 — Record v59 control-plane release evidence

PR: #602
Branch: `docs/nova-v59-deployment-602`

## Problem / goal

Record the protected deployment evidence for PR #601's v59 IAM role guidance
and reconcile its hosted v58 plan-only failure. This is an evidence update;
it does not claim a valid generated Terraform plan or customer workload.

## Current repo state

- Backend main/control plane is PR #601 merge
  `474a66d736d796c3101a50e45bfe0271e6d72815`; merged-main CI
  `46415082057` passed all seven checks.
- Protected plan `46415856312` was applyable and complete: 0 adds, 8 updates,
  0 destroys/replacements, one existing drift update, and eight unchanged
  outputs. The plan updated six Lambda packages and the plan-only CodeBuild
  package reference. IAM actions, resource scope, and conditions matched
  before/after. Hosted certification remained disabled.
- Protected exact-saved-plan apply `46416835445` succeeded, including database
  migration verification. AWS account `654654474502` was verified;
  `/healthz` returned HTTP 200. All six Lambda functions had package hash
  `pnN6Mgk8/iGUUUWwhRwOVpoDE4PpCQLM+H5AjzFrmR8=`. The exact versioned release
  ZIP matched the deployed API Lambda hash.
- Review revision `f5991b07-ffb4-4646-bdd8-c68cf25cd660` remains `SUBMITTED`,
  `decision=null`, with source digest
  `fd5fe3df754750cbb62ab06c4d41c125d0aa3c12bb7304917f5ed3905f272d14`.
- Hosted v58 run `b35abd43-0302-40f3-ac0a-7c50d837dd9b` failed before
  CodeBuild/Terraform with `unsafe_resource_scope` on `aws_iam_role.name`:
  two attempts/one repair, 19,048 input tokens, 4,115 output tokens,
  18,484 ms, cost unavailable. No artifact or workload was created. Preserve
  the failed run; do not retry it.
- PR #601's v59 implementation is deployed. One new same-digest review
  revision and one hosted v59 plan-only result remain to be recorded.

## Research / references used

- PR #601 and its test evidence contain the v59 prompt behavior, local tests,
  CI/review evidence, and v58 hosted diagnostics.
- `scripts/summarize_terraform_plan.py` emits the bounded, value-free plan
  summary used to inspect the protected plan.
- `apps/api/src/davdeploy/service.py` and `apps/api/src/davdeploy/main.py`
  enforce submitted, unapproved generated-plan requests and a no-apply plan
  execution boundary.

## Work planned for the PR

- Reconcile PR #601 exact release, migration, health, package identity, and v58
  failure evidence.
- Record one fresh same-digest review-only revision and its unapproved state,
  then one hosted v59 plan-only outcome after submission.
- Keep customer approval/apply/destroy and GPU certification outside this PR.

## Acceptance criteria

- [x] PR #601 exact protected release, migration, health, and package identity
      are independently verified.
- [x] v58 terminal failure is recorded with safe diagnostics and no-workload
      outcome.
- [ ] One fresh same-digest revision is submitted with no decision.
- [ ] One hosted v59 plan-only result and next diagnostics are recorded.
- [ ] PR checks/review pass and changes merge through the PR workflow.

## Acceptance status

- [x] Protected plan/apply and migration passed for exact PR #601 SHA.
- [x] AWS account, health endpoint, all six Lambda package hashes, and exact
      versioned artifact hash match verified.
- [x] v58 failure is preserved; no workload or plan artifact exists.
- [ ] Hosted v59 request/result.
- [ ] CI/review/merge.

## Tests / validation performed

Documentation conventions and `git diff --check` pass. This PR changes evidence
only; no runtime code or infrastructure configuration changes are included.

## Evidence files produced

- `docs/test/test602.md` records exact PR #601 deployment and v58 failure
  evidence and will include the next v59 result.

## Follow-up work

Continue to the first valid inspectable hosted saved plan, then complete the
first hosted application lifecycle gate. Preserve approval, cost, health,
recovery, destroy, and absence checks before any workload apply is considered.

## Boundaries

- Do not retrieve raw Nova output, saved plan/state, credentials, or signed
  artifacts.
- No customer workload approval/apply/destroy or GPU certification is claimed.
- Keep the full implementation handoff and credential map local-only.
