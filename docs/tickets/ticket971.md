# ticket971 — preserve trusted ownership tags in generated plans

PR: https://github.com/Bepoadewale/davdeploy/pull/971
Branch: `codex/paid-readiness-release1-owner-tags`

## Problem / goal

A hosted plan request failed while validating its generated Terraform proposal. The proposal included a user/model-supplied tag named `davdeployworkspace`; ownership validation rejected the whole proposal before trusted ownership tags could be applied. Make this failure resilient without allowing proposal-supplied ownership values to affect resource ownership.

## Current repo state

- Main is `5a623c3cf3390d16c105f924887910045035aca3` (Release 6 PR #959).
- Hosted plan run `94f1f995-0250-45d7-be0b-8570e567a874` failed with `TERRAFORM_PLAN_REJECTED` / `PlanOwnershipError`.
- The encrypted proposal was inspected in memory; it contained the reserved key `davdeployworkspace` with the value `spoofed`.
- `inject_trusted_ownership_tags` currently rejects any user-supplied tag whose key begins with `davdeploy` (case-insensitive).
- The existing regression expects the entire plan to fail for such a key.
- No customer infrastructure was approved or applied.

## Research / references used

- `apps/api/src/davdeploy/generated_plan_ownership.py`, `inject_trusted_ownership_tags`.
- `tests/test_generated_plan_ownership.py`, reserved ownership-tag regression.
- Hosted run `94f1f995-0250-45d7-be0b-8570e567a874` and CodeBuild failure detail.
- Ownership tags are derived from `PlanOwnershipScope.tags()` and are required for tenant-scoped resource ownership and cleanup.

## Work planned for the PR

- Remove proposal-supplied keys beginning with `davdeploy`, case-insensitively, from supported resource tag maps.
- Overlay the server-derived ownership tags after filtering, so only trusted values can occupy reserved keys.
- Preserve ordinary customer tags.
- Replace the regression that expects rejection with checks that spoofed lowercase/mixed-case reserved keys are discarded, trusted values are present, and ordinary tags survive.
- Repair the malformed command steps in the Nova draft-contract workflow that prevented it from validating relevant code changes.
- Run the hosted CI workflow and record its final run.
- Release only after required checks pass, then perform the next read-only canary and one hosted plan smoke. Keep that plan unapproved until its full contents are reviewed.

## Acceptance criteria

| Criterion | Status |
|---|---|
| Proposal-supplied reserved keys cannot override or remove trusted ownership tags. | Implemented; regression passed in hosted CI run `52843864509` |
| Non-reserved customer tags remain intact. | Implemented; regression passed in hosted CI run `52843864509` |
| A regression covers case-insensitive reserved-key filtering. | Implemented; hosted CI run `52843864509` passed |
| Hosted CI passes on the final PR head, including the Nova draft-contract workflow. | Passed: run `52843864509`, head `cb8a53302548912707f0e24161b924fce936f2b0` |
| Protected release and hosted plan smoke reach a safe saved-plan state. | Pending |
| No customer plan is approved or applied by this change. | In scope; verify during execution |

## Acceptance status

The ownership-tag sanitization and regression are implemented. The first CI attempt exposed required ticket headings and the next attempt exposed the same missing heading in a parallel contract test, both now corrected. The Nova draft-contract workflow also had malformed pytest step commands; those are being repaired so this path can validate relevant changes. Hosted CI passed on `cb8a53302548912707f0e24161b924fce936f2b0` in run `52843864509`. Protected release and hosted-plan evidence remain pending.

## Tests / validation performed

- `git diff --check` — passed.
- Hosted CI run `52842563665` — 3,698 passed, 1 failed because the ticket lacked a required heading; docs conventions and local end-to-end stopped on that same root cause. The heading is now present.
- Nova draft-contract workflow run `52842915419` — failed before starting jobs; its checked workflow contained malformed pytest command steps. The commands are being corrected in this PR.
- No local test suite run; validation uses hosted CI.

## Evidence files produced

- `docs/test/test971.md` — baseline hosted failure and follow-up evidence.
- `docs/status/paid-readiness-release-1-owner-tags.md` — scoped failure summary.

## Validation and evidence

- Baseline hosted failure: run `94f1f995-0250-45d7-be0b-8570e567a874`.
- `git diff --check` — passed. Validation will use hosted CI only; no local test suite.
- Final CI run and any hosted smoke will be added here before the PR is marked ready.

## Boundaries

- Do not weaken tenant isolation, ownership tagging, exact-plan approval or protected apply controls.
- Do not trust proposal-supplied ownership values.
- Do not approve or apply the customer plan as part of this repair.
- Do not create customer AWS resources.

## Follow-up work

After release, verify permission preflight and the hosted plan's provider schema, ownership manifest, policy findings, price evidence and exact Terraform actions before considering customer approval.
