# test604 — combined Nova secret-reference and resource-shape repair

Date: 2026-11-30

Execution type: Offline unit/integration tests for Nova proposal validation and
bounded repair guidance. No Nova hosted run or AWS customer workload was
started by this PR.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic source plan; its repository contents were not
retrieved by this PR.

Commit: Implementation commit
`f8be402dc77c2a53a221b6d25e601dfeacff9201`, based on
`e7d1cfb011bf161f9f07988d844391890ccd2bea` (merged PR #603).

AWS account: `654654474502` (used by the preceding hosted test, not accessed by
the PR's offline implementation tests).

AWS region: `us-east-1` (used by the preceding hosted test, not accessed by the
PR's offline implementation tests).

## Resources created

None by PR #604's offline tests. The preceding v60 hosted run failed before
CodeBuild/Terraform and created no plan artifact or customer workload.

## Commands executed

- Focused generation/review/run pytest suites — 196 passed.
- Full `make verify` — 2,207 passed; Ruff, Actions configuration, OpenAPI,
  and Compose syntax passed. No local containers were started.
- Documentation convention check and `git diff --check` passed.

## Observed result

The predecessor test file, `docs/test/test603.md`, now records protected
deployment of PR #603 and hosted v60 run
`a0b481ae-d8d8-4667-b7ca-61639d27d429`. That run failed during proposal
validation with two fixed feedback issues in one repair: an RDS secret reference
in a disallowed Lambda argument and an undeclared resource-object key. It failed
before CodeBuild/Terraform and created no plan artifact or workload.

- Prompt v61 adds a high-priority combined repair rule: relocate the existing
  typed secret reference only to the supported Lambda environment map, preserve
  the resource and behavior, and rebuild resource objects using the exact
  allowed keys.
- Offline regression coverage sends both feedback items to the same bounded
  repair attempt, checks the corrected typed reference, and confirms the
  rejected object key/value never enters the prompt feedback.
- The typed validator, accepted resource types, policy, execution, and approval
  behavior are unchanged.

## Validation

- Focused suite: `tests/test_terraform_generation.py
  tests/test_customer_plan_review.py tests/test_nova_plan_runs.py` — 196 passed.
- Full `make verify`: 2,207 passed; Ruff, Actions configuration, OpenAPI
  snapshot, and `docker compose config --quiet` passed. No local containers
  were started. One existing Starlette/httpx deprecation warning was emitted.
- Documentation conventions and `git diff --check`: passed.
- Required GitHub CI run `46445609233` passed all seven checks on head
  `6b41ad4fd7d6faf868214c1fce2f906afa325be6`, including hosted `local-e2e`.
  Automated code review on that head completed with no findings.
- Protected merge-SHA deployment and one fresh post-deployment v61 hosted
  plan-only run: pending.

## Teardown

None required; PR #604's offline tests create no cloud resources or local
containers.

## Final boundary

No raw proposal, saved-plan bytes, Terraform state, credentials, or signed
artifact URL was retrieved. No customer plan was approved, applied, or
destroyed. The fresh review revision remains submitted and unapproved. This
work does not establish customer deployment, lifecycle certification, or GPU
readiness.
