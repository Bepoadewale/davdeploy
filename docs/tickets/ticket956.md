# ticket956 — Release 2 private repositories and compatibility

PR: #956
Branch: codex/paid-readiness-release-2

## Problem / goal

Customers need to select private GitHub repositories and know whether DavDeploy supports their application layout before cloud planning begins. Private builds must use narrowly scoped, short-lived source access and an immutable reviewed commit.

## Current repo state

- Backend main includes merged paid-readiness roadmap PR #954 at `85abb78d`.
- The roadmap assigns B2, B7 and BD7 to Release 2. Paired frontend PR #137 handles F4, FD3 and FD4; the connected-repository picker for F3 already exists.
- Hosted Release 1 certification is still incomplete. No Release 2 private-source hosted build has run.

## Release 1 prerequisite evidence

- The current immutable discovery and Nova apply templates were published by the monitored template-host apply `template-host-release1-20261229a`; both content-hash objects were verified in S3.
- Hosted environment canary `52587981142` passed for main commit `85abb78d`.
- Protected Terraform plan `52588482228` stopped during configuration validation before Terraform ran. The repository-level `NOVA_APPLY_ROLE_TEMPLATE_URL` still pointed at an older content hash. That variable now points at the verified current object. The workflow prohibits a second plan for the same commit, so the next protected plan must follow a new main commit and a fresh same-commit canary.

## Research / references used

- `AGENTS.md` and `docs/DEVELOPMENT_WORKFLOW.md`
- `docs/PAID_CUSTOMER_READINESS.md`
- `docs/architecture/customer-aws-connection.md`
- GitHub App installation-token API: https://docs.github.com/en/rest/apps/installations#create-an-installation-access-token-for-an-app

## Work planned for the PR

- Restrict private source access tokens to one installed repository and `contents:read`.
- Resolve branch names to a full commit SHA during analysis and use that same SHA in the approved build path.
- Add deterministic root-layout compatibility results and block unsupported repositories before intent generation or cloud planning.
- Add focused tests and document private-source handling and supported layouts.
- Keep GitHub App authentication available through filtered-clone checkout, and accept a new source commit only from the signed, configured-branch deploy-on-push path.
- Clear the installation token from the build process immediately after checkout, before packaging and AWS artifact operations.

## Acceptance criteria

- [x] Private source analysis and build paths use an immutable full commit SHA.
- [x] The GitHub App token request is scoped to one repository and contents read permission.
- [x] Unsupported root layouts are rejected before paid planning.
- [x] Private-source and compatibility boundaries are documented.
- [x] Current-head GitHub CI passed after the final token-clearance refinement (run `52589886086`, head `3dc8c338`).
- [ ] Hosted private repository build confirms the complete source-to-artifact path.

## Acceptance status

- Current code CI passed on `3dc8c338`; hosted private-source acceptance remains pending.
- The PR does not certify that a private repository has been built in the hosted product.

## Tests / validation performed

- No local test suite was run, following the owner's CI-first instruction for this project. Required GitHub Actions checks validate the candidate.
- A real hosted private GitHub build remains unverified.

## Evidence files produced

- `docs/architecture/private-repository-builds.md`
- `docs/test/test956.md`

## Boundaries

This change does not approve plans, expand AWS customer permissions, or execute customer infrastructure. The token is short-lived and scoped to a single repository. CodeBuild build-metadata access remains restricted to control-plane roles as documented.

## Follow-up work

Run current-head CI, address findings as a release-level batch, then certify a private repository build through the controlled hosted path when Release 1's protected environment gate is available.
