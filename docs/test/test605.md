# test605 — exact API Gateway route health target

Date: 2026-11-30

Execution type: Offline tests for deterministic proposal normalization and
bounded validator feedback. No hosted Nova run or customer workload is started
by this PR.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic source plan; source contents were not retrieved.

Commit: Implementation commit pending; based on
`23debef0706f683bb5a31caa95943b4edb85cebe` (merged PR #604).

AWS account: `654654474502` (used by the preceding hosted test, not accessed by
PR #605's offline tests).

AWS region: `us-east-1` (used by the preceding hosted test, not accessed by
PR #605's offline tests).

## Resources created

None by PR #605's offline tests. Hosted v61 run
`e55ab3aa-8c95-4280-88ac-2870fb18be77` failed before CodeBuild/Terraform and
created no plan artifact or customer workload.

## Commands executed

- Focused tests: 175 passed across `test_terraform_generation.py` and
  `test_generated_deployment_contract.py`.
- Full `make verify`: 2,207 passed; Ruff, Actions configuration, OpenAPI, and
  Compose syntax checks passed.
- Documentation conventions and `git diff --check`: passed.
- Automated review found that a second resource with the same API route key
  could be filtered before uniqueness checking. The normalizer now counts all
  matching routes on that API first; the duplicate-route regression and full
  `make verify` passed after the fix.
- Required GitHub CI and code review: pending.
- Protected merge-SHA deployment and a fresh v62 plan-only run: pending.

## Observed result

The triggering v61 failure is recorded in `docs/test/test603.md` and
`docs/test/test604.md`. Safe validator feedback reported an `http_response`
assertion targeting an `aws_apigatewayv2_route`. The exact proposal, target
resource IDs, and source text were not retrieved.

## Teardown

None required; no cloud workload resources or local containers were created by
this PR's tests.

## Final boundary

This implementation test does not prove that a hosted saved plan exists, that a
customer workload was deployed, or that GPU/lifecycle acceptance has passed.
