# ticket652 — diagnose managed RDS secret binding resource types

PR: https://github.com/Bepoadewale/davdeploy/pull/652
Branch: `fix/nova-secret-binding-diagnostics-652`

## Problem / goal

The single v100 hosted plan-only request `914f27fc-f87f-4252-9db8-c0673d1b01b8` failed with `proposal_invalid` after five attempts and four repairs. Safe feedback reported `secret_consumer_binding_not_compiled` with `secret_binding_issue_categories=[resource_type_mismatch]`, plus `unsupported_secret_output`. The bounded category did not identify which selected database, Lambda, or inline role-policy resource type mismatched, so the output failure could not be confidently attributed to one binding link.

Advance the next candidate with precise value-free mismatch diagnostics and fixed repair guidance. Preserve strict proposal validation, tenant boundaries, and plan-only/customer approval boundaries.

## Current repo state

- v100 is deployed at main SHA `702270664fd35a894c10de6ebcd9068b6bd522f1`; its protected Terraform apply succeeded and the release package, migrations, and API health were verified.
- The source customer plan remains `APPROVAL_REQUIRED`; source digest `0000592406b0c0ab957b4cce5ac893f2fbaa9831b0991a098ffa934054129505`.
- Review revision `936a90fa-6464-4108-baf5-d21f67daeee3` is `SUBMITTED`, undecided, and `UNEXECUTED_APPROVAL_ONLY`.
- v100 hosted run `914f27fc-f87f-4252-9db8-c0673d1b01b8` is terminal `FAILED`; do not replay it. No proposal artifact or customer workload change was produced.
- The v100 protected apply was queued at the GitHub `terraform-apply` environment gate. The exact pending-deployment record explained the long apparent run; after authorized approval it completed successfully. This is recorded in `docs/test/test652.md`.
- API preflight with `urllib` received Cloudflare 1010 due to the client signature; the repository's supported `ProductApiClient` authenticated successfully. Use that client for hosted API checks.
- Owner preference: do not run local test suites for this Nova goal. Use required GitHub CI and the hosted acceptance gate.

## Research / references used

- Sanitized generated-run detail for v100 run `914f27fc-f87f-4252-9db8-c0673d1b01b8`; no raw model response or customer payload was read.
- `apps/api/src/davdeploy/terraform_generation.py`: typed RDS secret consumer normalization, bounded categories, and fixed feedback.
- `apps/api/src/davdeploy/generated_deployment_contract.py`: supported resource contract and strict output validation.
- `docs/DEVELOPMENT_WORKFLOW.md`: batch related fixes, perform read-only preflight before one hosted request, and keep one watcher per run.

## Work planned for the PR

- [x] Split `resource_type_mismatch` into database, Lambda, and role-policy mismatch categories without exposing resource IDs or model values.
- [x] Give the mismatch a fixed repair naming the required types: `aws_rds_cluster`, `aws_lambda_function`, and `aws_iam_role_policy`.
- [x] Add bounded output diagnostics that explain unsupported secret output types without exposing output names, resource IDs, or model values.
- [x] Add regression coverage for exact categories, fixed guidance, and sanitizer boundaries. The suite was not run locally.
- [x] Record v100 deployment, preflight, and terminal hosted result in `docs/test/test652.md`.
- [x] Extend the shared workflow guide with the supported API-client check and the exact-run pending-deployment check discovered during this cycle.
- [ ] Merge only after final-head CI passes, then run one protected exact-SHA control-plane release and one clean-preflight hosted request.

## Acceptance criteria

- The normalizer remains strict and does not silently change a mismatched resource type.
- Diagnostics distinguish the exact binding link that failed while retaining only allowlisted categories.
- Unsupported secret output feedback remains value-free and indicates the expected RDS-managed output contract.
- GitHub CI passes on the final PR head; no local test suite is run.
- At most one fresh hosted plan-only request is made after release and preflight; no direct Bedrock request occurs.
- No customer plan approval, workload apply, or destroy occurs. If a valid artifact is produced, stop at the customer decision boundary.

## Acceptance status

- The v101 implementation and evidence are in draft PR #652.
- All seven required CI checks passed on code/evidence snapshot `45e71231` in run `47301179532`; final PR checks remain the merge gate for this documentation update.
- Protected release and v101 hosted acceptance remain pending.

## Tests / validation performed

- No local test suite was run, per the active Nova owner preference.
- `git diff --check` passed.
- Initial PR run `47298433633` found missing documentation markers; the ticket and evidence file were corrected.
- PR run `47298697774` passed docs conventions, policy, cloud contracts, secrets, and supply chain; Python and local-e2e stopped at Ruff `F821` for a missing fixed-guidance test import. That import was added.
- PR run `47299538239` passed docs conventions, policy, cloud contracts, secrets, and supply chain; Python and local-e2e found three test expectation issues: an assertion requiring normalized input where the test intentionally passed none, combined guidance taking precedence when test rationales were missing, and exact expected feedback omitting the new safe categories. Those expectations are corrected; final-head checks are pending.
- Code commit `413377e9` passed docs conventions, cloud contracts, local-e2e, policy, Python, secrets, and supply chain (7/7) in run `47300382050`.
- Evidence snapshot `45e71231` passed docs conventions, cloud contracts, local-e2e, policy, Python, secrets, and supply chain (7/7) in run `47301179532`. The final PR check suite validates the resulting documentation update before merge. No local test suite was run.

## Evidence files produced

- `docs/test/test652.md` records the v100 release, preflight, and terminal hosted failure. It will be extended with v101 release and hosted results.

## Boundaries

Do not inspect or persist raw Nova output, credentials, signed URLs, saved-plan bytes, or Terraform state. The generated plan remains review-only. Diagnose and batch all actionable failures before preparing a later candidate.

## Follow-up work

- Correct the required evidence/ticket markers, then keep the single PR checks watcher active until all final-head checks pass.
- Merge only after final-head CI passes, release only through the protected exact-SHA plan/apply workflow, and make at most one fresh hosted request after read-only preflight.
- Never approve, apply, or destroy the customer workload; stop at the customer decision boundary if a valid artifact appears.
