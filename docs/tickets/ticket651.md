# ticket651 — Nova managed RDS secret environment repair

Branch: `fix/nova-v100-secret-env-guidance-651`

PR: https://github.com/Bepoadewale/davdeploy/pull/651

## Problem / goal

The single v99 hosted plan-only request `2feb0058-a08e-452b-b0a6-666aa3441346` failed without producing a proposal artifact. Safe diagnostics report `structured_response_invalid` / `tool_use_shape_invalid` and a credential validation issue with `secret_binding_issue_categories=[lambda_environment_conflict]`.

The trusted normalizer grouped several Lambda environment failures under `lambda_environment_conflict`: an invalid block count, invalid block/map shape, or a conflicting value under the selected environment variable. The v99 diagnostic did not expose which cause occurred, and its feedback says to keep one Lambda environment block without telling the model to omit the selected key so trusted code can insert the reference. The tool-use failure category also does not identify which safe shape check failed.

Advance the contract to v100 with explicit, value-free repair guidance, precise bounded categories for Lambda environment conflicts, and specific categories for tool-use response shape failures. Preserve the strict proposal/security checks and customer graph.

## Current repo state

- Main/deployed control-plane SHA: `8ccdcb3f7ee9ac9a02a260c5c59faf9be4dcd2e3` (v99).
- Protected exact-SHA plan `47272009327` and apply `47272815492` succeeded; the v99 release and migrations are verified. Hosted certification remains disabled.
- v99 hosted run `2feb0058-a08e-452b-b0a6-666aa3441346` is terminal `FAILED`; no proposal hash, artifact, or Terraform plan exists. Never replay it.
- The customer source plan remains `APPROVAL_REQUIRED`. Do not approve, apply, or destroy the customer workload.
- Owner instruction: no local test suites for the active Nova goal. Use GitHub CI and the one hosted request after release and preflight.

## Research / references used

- Safe API diagnostics for run `2feb0058-a08e-452b-b0a6-666aa3441346`; no raw model output or customer payload was accessed.
- `apps/api/src/davdeploy/terraform_generation.py`: managed RDS secret consumer compilation, fixed repair guidance, diagnostics, and prompt identity.
- `apps/api/src/davdeploy/model_gateway.py`: strict tool-use response validation. v100 adds only fixed subcategories; it does not relax validation or retain provider response content.
- The normalizer’s existing tests already cover a conflicting selected environment variable; v100 makes that failure category precise and tells the model to omit that one key while preserving all other environment values.

## Work planned for the PR

- [x] Record v99 plan, apply, read-only preflight, and terminal hosted result in `docs/test/test650.md`; mark ticket650's v99 gate complete.
- [x] Tell the proposal generator to omit the binding-selected `_SECRET_ARN` key from the Lambda environment map so trusted code supplies its typed reference.
- [x] Split Lambda environment diagnostic categories into block count, block shape, variables-map shape, and selected-variable conflict.
- [x] Split tool-use response diagnostics into stop reason, tool count, content block count, tool name, and input shape.
- [x] Advance prompt identity and current fixtures to v100; add regression coverage for safe repair guidance and diagnostic categories.
- [x] No local test suite was run.
- [x] Open and review the focused PR; all seven required GitHub CI checks passed on code revision `090a1d72b7caae423890636d2ccd94b0cbe65acc` in run `47281923507`. The docs/evidence revision `57c06feb` also passed all seven checks in run `47282729279`.
- [ ] Run protected exact-SHA plan/apply, then fresh read-only preflight and at most one v100 plan-only request.

## Acceptance criteria

- A conflicting selected secret variable receives fixed instructions to omit only that key while preserving unrelated variables; no model-authored reference or secret value is retained.
- Invalid Lambda environment shapes emit bounded subcategories without exposing variable names or values.
- Tool-use response failures identify a fixed structural cause while preserving strict schema checks.
- Prompt identity is v100 and all required GitHub CI checks pass on the final PR head.
- One v100 hosted request follows merge, protected release, and clean read-only preflight. No direct Bedrock probe occurs.
- No customer plan approval, apply, or destroy occurs. If a valid artifact is produced, stop at the customer decision boundary.

## Tests / validation performed

- Regression cases were added to `tests/test_terraform_generation.py` and `tests/test_queue_and_model_gateway.py`.
- Initial PR CI run `47280170993` had 3 failures (docs-conventions, Python, and GitHub Docker end-to-end) and 4 passes. It exposed one missing `PR:` document marker and two assertions whose expected phrases did not match the fixed guidance; the same assertions failed in both Python and Docker end-to-end. These are corrected in the follow-up commit; record the final-head run before merge.
- Follow-up CI run `47280825828` passed cloud-contracts, local-e2e, policy, Python, secrets, and supply-chain; docs-conventions required the exact heading `## Research / references used`. That heading and the remaining required acceptance/teardown markers are corrected in final head `090a1d72`.
- No local tests were run, per owner instruction. CI run `47281923507` passed docs-conventions, cloud-contracts, local-e2e, policy, Python, secrets, and supply-chain (7/7) on code revision `090a1d72b7caae423890636d2ccd94b0cbe65acc`; the docs/evidence revision `57c06feb` passed all seven in `47282729279`.
- v99 failure diagnostics and deployment evidence are recorded in `docs/test/test650.md`.

## Evidence files produced

- `docs/test/test650.md` records v99 release, preflight, and failure.
- This ticket records the v100 implementation and CI/release evidence as it completes.

## Acceptance status

- The v100 implementation, regression coverage, and v99 hosted evidence are in draft PR #651.
- GitHub CI runs `47281923507` and `47282729279` passed 7/7 on the v100 code revision and its docs/evidence follow-up. No local tests were run.
- No customer workload approval, apply, or destroy occurred.

## Boundaries

This is plan-only customer acceptance. No customer workload approval, apply, or destroy. Do not inspect or persist raw Nova output, credentials, signed URLs, or saved-plan/state bytes.

## Follow-up work

- Merge PR #651 after the final 7/7 CI pass.
- Release only through the protected exact-SHA plan/apply workflows and inspect the sanitized plan summary.
- Run a fresh read-only preflight and at most one v100 hosted request; never replay terminal failures.
- Stop at the customer decision boundary if a valid proposal artifact is produced.
