# ticket652 — diagnose managed RDS secret binding resource types

PR: https://github.com/Bepoadewale/davdeploy/pull/652

## Problem / goal

The single v100 hosted plan-only request `914f27fc-f87f-4252-9db8-c0673d1b01b8` failed with `proposal_invalid` after five attempts and four repairs. Safe feedback reported `secret_consumer_binding_not_compiled` with `secret_binding_issue_categories=[resource_type_mismatch]`, plus `unsupported_secret_output`. The bounded category does not identify which selected database, Lambda, or inline role-policy resource type mismatched, so the output failure cannot be confidently attributed to one binding link.

Advance the next candidate with precise value-free mismatch diagnostics and fixed repair guidance. Preserve strict proposal validation, tenant boundaries, and plan-only/customer approval boundaries.

## Current repo and hosted state

- v100 is deployed at main SHA `702270664fd35a894c10de6ebcd9068b6bd522f1`; its protected Terraform apply succeeded and the release package, migrations, and API health were verified.
- The source customer plan remains `APPROVAL_REQUIRED`; source digest `0000592406b0c0ab957b4cce5ac893f2fbaa9831b0991a098ffa934054129505`.
- Review revision `936a90fa-6464-4108-baf5-d21f67daeee3` is `SUBMITTED`, undecided, and `UNEXECUTED_APPROVAL_ONLY`.
- v100 hosted run `914f27fc-f87f-4252-9db8-c0673d1b01b8` is terminal `FAILED`; do not replay it. No proposal artifact or customer workload change was produced.
- Owner preference: do not run local test suites for this Nova goal. Use required GitHub CI and the hosted acceptance gate.

## Research / references used

- Sanitized generated-run detail for v100 run `914f27fc-f87f-4252-9db8-c0673d1b01b8`; no raw model response or customer payload was read.
- `apps/api/src/davdeploy/terraform_generation.py`: typed RDS secret consumer normalization, bounded categories, and fixed feedback.
- `apps/api/src/davdeploy/generated_deployment_contract.py`: supported resource contract and strict output validation.
- `docs/DEVELOPMENT_WORKFLOW.md`: batch related fixes, perform read-only preflight before one hosted request, and keep one watcher per run.

## Work planned

- [ ] Split `resource_type_mismatch` into the database, Lambda, and role-policy mismatch categories without exposing resource IDs or model values.
- [ ] Give each mismatch fixed guidance naming the required types: `aws_rds_cluster`, `aws_lambda_function`, and `aws_iam_role_policy`.
- [ ] Add bounded output diagnostics that explain why a secret output is unsupported without exposing output names, resource IDs, or model values.
- [ ] Add regression coverage for all exact categories, fixed guidance, and sanitizer boundaries.
- [ ] Record v100 deployment, preflight, and terminal hosted result in `docs/test/test652.md`.
- [ ] Merge only after final-head CI passes, then run one protected exact-SHA control-plane release and one clean-preflight hosted request.

## Acceptance criteria

- The normalizer remains strict and does not silently change a mismatched resource type.
- Diagnostics distinguish the exact binding link that failed while retaining only allowlisted categories.
- Unsupported secret output feedback remains value-free and indicates the expected RDS-managed output contract.
- GitHub CI passes on the final PR head; no local test suite is run.
- At most one fresh hosted plan-only request is made after release and preflight; no direct Bedrock request occurs.
- No customer plan approval, workload apply, or destroy occurs. If a valid artifact is produced, stop at the customer decision boundary.

## Validation / evidence

- Pending implementation and GitHub CI.
- `docs/test/test652.md` will hold the per-PR hosted acceptance and release evidence.

## Boundaries and follow-up

Do not inspect or persist raw Nova output, credentials, signed URLs, saved-plan bytes, or Terraform state. The generated plan remains review-only. Diagnose and batch all actionable failures before preparing a later candidate.
