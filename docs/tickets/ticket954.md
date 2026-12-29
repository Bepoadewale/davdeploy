# ticket954 — Coordinate eight paid-customer readiness releases

PR: #954
Branch: codex/paid-customer-readiness

## Problem / goal

The paid-customer readiness work was spread across 58 frontend, backend and documentation tasks. Deliver them in eight coordinated releases with shared outcomes and evidence, rather than creating a series of small disconnected PRs.

## Goal

Consolidate the previously identified 58 backend, frontend and documentation tasks into eight coordinated releases, then implement each release as a coherent customer outcome.

## Current repo state

- Backend main at start: a380d0b5. Hosted plan and four newly merged capability live certifications were still recorded as incomplete.
- The hosted-environment canary passed on the prior commit, while the Terraform plan workflow failed because the configured customer-discovery template URL did not serve the current checked-in template.
- Current task register is in docs/PAID_CUSTOMER_READINESS.md and mirrors the frontend register by task ID.

## Research / references used

- README.md
- docs/IMPLEMENTATION_STATUS.md
- docs/CUSTOMER_BETA.md
- docs/OPERATIONS_READINESS.md
- .github/workflows/terraform-plan.yml
- https://github.com/Bepoadewale/davdeploy/actions/runs/52374718884

## Work planned for the PR

- Map all 58 listed tasks exactly once to eight releases.
- Verify each item against current code and evidence, then update status instead of assuming every prior recommendation remains unbuilt.
- Complete Release 1 hosted release reliability, hosted plan verification, permission readiness, and documentation reconciliation.
- Continue with releases 2–8, coordinating paired frontend work under the same release and task identifiers.

## Acceptance criteria

- [x] Eight releases have customer outcomes, task IDs, owners and exit evidence.
- [x] All 58 task IDs appear once in the register.
- [ ] Release 1 hosted plan smoke passes after the template URL is published and updated.
- [ ] Customer role repair flow is verified.
- [ ] Release 1 hosted safety gate and permission handling have verifiable acceptance evidence.
- [ ] Documentation claims match latest released code and hosted evidence.
- [ ] Remaining releases are completed and their task status verified.

## Acceptance status

- [x] The 58 tasks are mapped once into the eight coordinated releases.
- [ ] Release 1 is implemented and hosted-certified.
- [ ] Releases 2–8 and their customer evidence are complete.

## Tests / validation performed

Use required GitHub CI for the current runnable changes. Per `docs/DEVELOPMENT_WORKFLOW.md`, do not run local test suites for the hosted Nova goal. Record the hosted release, read-only canary, protected Terraform plan and one review-only plan smoke in the PR evidence before closing Release 1.

## Boundaries

This roadmap excludes the four capabilities previously identified as merged and awaiting live certification. They remain governed by existing evidence records. It does not authorize customer AWS mutation or change customer infrastructure.

## Evidence files produced

- `docs/PAID_CUSTOMER_READINESS.md`
- `docs/test/test954.md`
- `scripts/hosted_plan_smoke.py`
- `tests/test_hosted_plan_smoke.py`

## Follow-up work

Keep this ticket current through the eight release sequence. Close only after all task rows are verified complete.

### Release 1 investigation

- The 2026-12-28 Terraform plan run failed its preflight because AWS_CONNECTION_TEMPLATE_URL did not point to the current customer-discovery-role content hash.
- The current checked-in discovery template hash is 35c078ff9b2d54aed24f1ee218a9efebc4a1af6997d3402df81bb80032f468e7.
- The template-host Terraform root publishes the checked-in file automatically, but its append-only retained key set did not yet include this current hash. This PR adds that retention key and a contract assertion.
- The permission preflight already returns all plan-scoped IAM gaps. The browser only displayed role-profile update actions and hid `PERMISSION_GAP` action/resource/decision details, so F9 is moved into Release 1 to give B5 a complete customer repair path.
- B3 is being implemented as `davdeploy-hosted-plan-smoke`: it accepts only the production API origin and an already submitted revision, uses a caller-supplied idempotency key, confirms the run is review-only, and never approves or applies. The smoke needs one hosted plan-generation run after the release and read-only canary pass.
- Remaining hosted work after CI: publish the new immutable object through the protected template-host apply, set the Terraform-plan environment URL to the published output, then run the required same-commit plan. This is required because the repository config cannot update external GitHub environment variables or publish an S3 object by itself.

### Validation update

- uv run --frozen --extra dev python -m pytest -q tests/test_customer_aws_connection_contract.py — 11 passed.
- The test verifies append-only template publication configuration and now asserts the current discovery template is retained for the next revision.
- Hosted Terraform plan/apply and customer-workload behavior remain unverified.
