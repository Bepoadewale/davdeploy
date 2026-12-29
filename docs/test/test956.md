# test956

Date: 2026-12-29
Execution type: GitHub CI only; no customer workload execution
Customer repository: none
Commit: Release 2 PR #956 candidate; exact CI head will be recorded below
AWS account: none
AWS region: none

## Resources created

None. This PR changes source-reading, build and compatibility behavior. No AWS customer resources or customer data were created.

## Commands executed

- GitHub Actions run `52581032249` found two Ruff formatting issues; targeted Ruff autofixes corrected them.
- GitHub Actions run `52581593415` found the missing evidence markers and complexity increases in `_create_intent`, `_create_serverless_certification_run` and `create_customer_image_build_for_revision`.
- GitHub Actions run `52583021474` passed lint and complexity; the test suite reported 3 failures and 3,647 passes. The failures were: repository discovery absent from the live-publishing setup; the fake GitHub response did not model the commit endpoint; and a compatibility assertion rejected the documented `index.handler` requirement. The fixtures and assertion are corrected in the current branch.
- GitHub Actions run `52588084756` passed on head `fb83cdf0`, including Python, local-e2e, cloud contracts, policy, Terraform security, supply chain, secrets and docs checks. This run predates the token-clearance refinement below.
- No local test suite was run, following the owner's CI-first instruction for this project.
- Batched review fixes keep short-lived GitHub App authentication available through filtered-clone checkout in both source builders. Regression coverage checks that credentials are cleared after checkout. A follow-up review also verified the token is removed from the process environment before AWS upload commands; this final refinement awaits CI.
- Deploy-on-push uses an internal trusted-webhook path for its new immutable commit; regular build requests remain pinned to the approved repository analysis.

## Observed result

The first Release 2 candidate and the initial review-fix candidate passed GitHub CI. The final token-clearance refinement still needs current-head GitHub Actions verification.

## Teardown

No customer workload or AWS resource was created, so no teardown was required.

## Final boundary

The private-source build path is not hosted-certified. A real private GitHub repository must be built through the controlled hosted path before Release 2 can be marked complete.
