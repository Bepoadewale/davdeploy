# ticket956 — Release 2 private repositories and compatibility

PR: #956 (draft)
Branch: codex/paid-readiness-release-2

## Problem / goal

Customers need to select private GitHub repositories and know whether DavDeploy supports their application layout before cloud planning begins. Private builds must use narrowly scoped, short-lived source access and an immutable reviewed commit.

## Current repo state

- Backend main includes merged paid-readiness roadmap PR #954 at `85abb78d`.
- The roadmap assigns B2, B7 and BD7 to Release 2. Paired frontend PR #137 handles F4, FD3 and FD4; the connected-repository picker for F3 already exists.
- Hosted Release 1 certification is still incomplete. No Release 2 private-source hosted build has run.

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

## Acceptance criteria

- [x] Private source analysis and build paths use an immutable full commit SHA.
- [x] The GitHub App token request is scoped to one repository and contents read permission.
- [x] Unsupported root layouts are rejected before paid planning.
- [x] Private-source and compatibility boundaries are documented.
- [ ] Current-head GitHub CI passes.
- [ ] Hosted private repository build confirms the complete source-to-artifact path.

## Acceptance status

- Implementation and documentation are in draft PR #956; CI and hosted acceptance are pending.
- The PR does not certify that a private repository has been built in the hosted product.

## Tests / validation performed

- No local test suite was run. Required GitHub Actions checks will validate this candidate.
- A real hosted private GitHub build remains unverified.

## Evidence files produced

- `docs/architecture/private-repository-builds.md`
- `docs/test/test956.md`

## Boundaries

This change does not approve plans, expand AWS customer permissions, or execute customer infrastructure. The token is short-lived and scoped to a single repository. CodeBuild build-metadata access remains restricted to control-plane roles as documented.

## Follow-up work

Run current-head CI, address findings as a release-level batch, then certify a private repository build through the controlled hosted path when Release 1's protected environment gate is available.
