# test573 — Hosted v32 feedback and managed RDS reference normalization

Date: 2026-11-28

Execution type: Hosted plan-only generation failure plus synthetic local
contract regression tests. No workload apply was attempted.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation workspace; source contents were
not retrieved.

Commit: PR #573 implementation in progress.

AWS account: `654654474502`

AWS region: `us-east-1`

## Hosted v32 result

- Run `c5d6c546-5ac5-43c3-a907-a2c389caad7f` failed before Terraform planning
  as `NOVA_GENERATION_FAILED` / `proposal_invalid`, after two model attempts
  and one bounded repair. The allowlisted feedback issue was
  `unknown_reference_output`.
- The request used prompt `terraform-nova2-contract-v32` and model
  `us.amazon.nova-2-lite-v1:0`; observed usage was 15,355 input tokens,
  5,399 output tokens, and 26,812 ms. Estimated cost was unavailable.
- No plan artifact, CodeBuild plan, customer workload resource, approval,
  apply, destroy, or certification resulted. The revision remains unapproved.
- Raw model output, state, saved-plan values, and secrets were not retrieved.

## Resources created

None. Generation failed before provider planning and customer resource creation.

## Commands executed

- Authenticated CLI GET for the exact plan-run status, printing only
  allowlisted status and sanitized diagnostic fields.
- Focused local suites before the implementation change:
  `pytest tests/test_nova_managed_secret_normalization.py tests/test_terraform_generation.py tests/test_customer_plan_review.py tests/test_nova_plan_runs.py -q`
  — 175 passed.
- The focused generation/review/run suites passed after the implementation
  change: 176 passed.
- `GITHUB_PR_NUMBER=573 make verify` passed: 2,120 tests, Ruff, Actions
  configuration, OpenAPI snapshot, and Compose configuration syntax.
- Documentation convention checks and `git diff --check` passed.
- CI run `46175200469` passed all seven checks; automated review found no
  findings at implementation head `6fbec8a`.
- Evidence head `08dd7df` passed all seven checks in CI run `46175678542`.
- Protected release and the next hosted plan-only run are pending.

## Observed result

The deployed bounded repair did not correct an undeclared output path on the
managed RDS secret reference. PR #573 extends only the existing unambiguous
RDS-to-Lambda secret normalizer; wrong targets, types, declared-but-mismatched
outputs, and ambiguous resource/consumer sets stay subject to strict
validation. Synthetic validation now confirms the normalized proposal passes
the shared contract while the original model output remains unchanged.

## Teardown

No workload resources were created; no teardown was needed.

## Final boundary

This is not a successful Terraform plan or a customer deployment. The source
revision remains unapproved; no Nova workload has been applied, operated,
destroyed, or certified. A later review-only plan must not be treated as
application behavior or lifecycle evidence.
