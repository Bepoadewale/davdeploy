# test583 — Field-level Nova plan-access repair feedback

Date: 2026-11-29
Execution type: Hosted v41 plan-only failure evidence and synthetic feedback regressions
Customer repository: `Bepoadewale/davdeploy`
Commit: implementation `d2f91854` based on merged #582 SHA `8e06e7ca`
AWS account: `654654474502`
AWS region: `us-east-1`

## Resources created

No customer workload resources were created. The hosted v41 request failed
before CodeBuild or Terraform planning; it has no plan artifact.

## Hosted control-plane release evidence

- Exact main SHA: `8e06e7ca8caf96a64da4e099ceaa5fb4d793a962` (PR #582).
- Protected plan run `46261277886`: 0 adds, 8 changes, 0 destroys; plan was
  complete and applyable. The IAM policy action list and conditions were
  unchanged; the release-object ARN moved to the #582 ZIP key.
- Protected apply run `46262117630`: 0 added, 8 changed, 0 destroyed. GitHub
  required the `terraform-apply` environment gate; it was approved for this
  exact reviewed saved plan. The apply completed successfully.
- Database migrations completed successfully and `https://api.davdeploy.tech/healthz`
  returned HTTP 200.
- All six control-plane Lambda functions report `Active`,
  `LastUpdateStatus=Successful`, and the same code hash.

## Hosted customer-plan evidence

- Source deployment plan:
  `539f558d-16cf-4359-921a-9205a7e81bfe`.
- New review-only revision:
  `4785536b-bfd8-45c7-994c-c68db05c628a`; content digest remains
  `fb7384977baea8ff63b83d19be71ff5e0fcd54d45b19466a4f79a9722779cd4e`.
  The revision is `SUBMITTED`, decision is null, and execution is
  `UNEXECUTED_APPROVAL_ONLY`.
- The failed run had `started_at` null and returned no artifact; no CodeBuild
  build or Terraform plan was produced.
- One fresh run was queued with an idempotency key:
  `a21e51e0-2de3-4b92-bfc0-d5966eb3501a`.
- Safe diagnostics: `NOVA_GENERATION_FAILED`, failure code
  `plan_access_profile_mismatch`, issue `unsafe_resource_scope`, prompt v41,
  two attempts/one repair, 16,708 input tokens, 4,150 output tokens, and
  28,247 ms. The recorded estimated-cost field is null; applying observed
  Nova 2 Lite Standard token rates gives `$0.01692614`, not a metered charge.
- The diagnostic did not include the generated proposal, resource IDs, or
  values. No saved plan, artifact, customer approval, or customer apply exists.

## Validation performed

- Focused suites before review correction passed: 209 tests across `test_nova_plan_access.py`,
  `test_terraform_generation.py`, `test_nova_plan_runs.py`, and
  `test_customer_plan_review.py`.
- Seven targeted feedback regressions passed, including IAM
  attachment-before-role/policy path and referenced-role-name attribution.
- `GITHUB_PR_NUMBER=583 make verify ...` passed after the three review
  corrections: 2,139 tests, Ruff, Actions
  configuration, OpenAPI snapshot, and Compose syntax.
- Automated review findings: when an IAM policy attachment preceded its
  referenced role or policy, invalid role/policy names and paths could be
  labeled as attachment fields. The fixes report only the target resource's
  safe field label.
- Documentation conventions passed. Implementation run `46267201693` and
  final code-head run `46269959397` passed all seven checks, including hosted
  `local-e2e`.
- Automated review of `d2f91854` found no remaining issues. Evidence-head CI
  is pending.
- No local Compose stack or clean-room cycle was started.

## Commands executed

- Protected Terraform plan and apply workflows for the merged #582 control-plane
  release; GitHub run IDs `46261277886` and `46262117630`.
- Authenticated CLI retrieval of the review revision and safe generated-plan
  run detail; no raw proposal or saved-plan bytes were retrieved.
- Focused regression suites and full `make verify` as listed above.

## Observed result

The v41 run failed within bounded generation because the fixed read-only
profile could not derive an exact scope for one proposed resource. The new v42
change adds only fixed safe type/field labels to that repair feedback. It does
not broaden access or prove a successful hosted plan.

## Teardown

Not applicable. No customer workload resources were created.

## Final boundary

The v41 run is a confirmed generation failure, not a plan or deployment. The
revision remains unapproved. v42 implementation tests only prove that safe
feedback is shaped and filtered correctly; a fresh hosted run after deployment
must prove whether Nova can produce a valid costed plan. If it does, the user
must approve that exact plan before any customer workload apply.
