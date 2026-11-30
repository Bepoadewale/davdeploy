# test610 — composed requirements supplied to Nova generation

Date: 2026-11-30

Execution type: Source implementation and offline validation; hosted verification
is pending. No customer plan approval or apply is authorized by this record.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation scenario; repository contents
were not retrieved for this source-only package.

Commit: Implementation in progress, based on
`50350791a5ffdfe48c3dd569eeee0adb0b48c09d` (PR #609).

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

No AWS or customer workload resources were created for this PR. No customer
plan was approved or applied.

## Commands executed

- Reconciled origin/main at `50350791a5ffdfe48c3dd569eeee0adb0b48c09d`.
- Confirmed local Terraform monitor has zero active operations.
- Reviewed source generation and architecture composition paths, including
  `service.py`, `planner.py`, `module_catalogue.py`, and `module_contracts.py`.
- Focused tests passed: `test_customer_review_preserves_composed_module_resource_and_policy_contracts`
  and `test_nova_generation_uses_typed_contract_and_stays_plan_only` (2 passed).
- Full `make verify` passed: 2,221 tests, Ruff, Actions configuration,
  OpenAPI snapshot, and `docker compose config --quiet`.
- The first full run exposed one stale assertion that expected the repair rule
  at the beginning of the task string. The assertion was updated to confirm the
  rule remains present after composition guidance, and the full rerun passed.
- The test runs emitted one pre-existing Starlette deprecation warning about
  `httpx`.
- PR #610 final-head CI run `46519226462` passed all seven checks, including
  GitHub-hosted `local-e2e`. Automated code review completed with no findings.
- Reconciled open PRs: #608, #519, and the new draft #610.
- Hosted run `6802f0ab-6a9a-466c-b66a-718cbc034075` is terminally failed before
  artifact/CodeBuild/Terraform with sanitized empty-resource feedback.

## Observed result

The source plan review builder omitted `architecture.module_contracts`
although the stored architecture planner creates them. This PR now copies those
contracts and an allowlisted capability list into the immutable review, and the
Nova task tells generation to use those contracts for required capabilities
without adding every possible module resource. A previous review of the same
synthetic plan also found fixture pricing and omitted application requirements;
these remain unmet and are not corrected by this PR unless separately
evidenced.

Implementation tests, full verification, documentation conventions, diff
checks, and final-head CI passed. Automated code review found no issues.
Protected release and one fresh post-release plan-only result remain pending.
No raw Nova response or secret value was inspected or recorded.

## Teardown

No resources were created, so no teardown command was required.

## Final boundary

No resources require teardown. Preserve the submitted review-only revision and
failed hosted run unchanged as audit evidence. No customer approval, apply, or
destroy has occurred.
