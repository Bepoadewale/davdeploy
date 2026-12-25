# ticket782: package the approved branch head and say which revision governs the deployment

PR: https://github.com/Bepoadewale/davdeploy/pull/782
Branch: `feat/source-package-head-and-revision-governance`

## Problem / goal

Two gaps remain for the customer UI after PR #781:

1. A deployment plan needs a source package built for that exact revision,
   but the build request requires a full commit SHA, which the static UI
   cannot look up. Every new revision, including a change to a deployed
   plan, would stop at "a successful pinned source-artifact build is
   required".
2. With a change pending on a deployed plan, the UI cannot tell which
   revision still governs the live deployment.

## Current repo state

`main` at `e8e38d2` (PR #781).

## Research / references used

- `create_customer_image_build_for_revision` already resolves the approved
  branch head through GitHub to one immutable commit.
- `revision_is_current` from PR #781.

## Work planned for the PR

- `build-artifact` without `source_commit` resolves the approved branch head
  through GitHub. The resolved value must be a 40-hex commit, and it is pinned
  as `DAVDEPLOY_CUSTOMER_SOURCE_COMMIT`. An explicit commit is still verified
  as before.
- Revision detail adds `governs_deployment` and `plan_revisions` (id, number
  and state, newest first, at most 20).

## Acceptance criteria

- [x] A build without a commit packages the branch head, pinned to one commit.
- [x] A malformed GitHub answer is refused.
- [x] The revision view says whether it governs, and lists the plan's revisions.
- [x] Suite, lint, pyright and the OpenAPI snapshot pass.

## Acceptance status

All criteria met.

## Tests / validation performed

- `test_artifact_build_without_a_commit_packages_the_approved_branch_head`.
- `test_revision_view_says_which_revision_governs_the_deployment`.
- `pytest`: 2740 passed; `make lint`, `pyright` (0 errors) and
  `make openapi-check` pass.

## Evidence files produced

None; covered by unit tests, then the hosted run.

## Boundaries

The build remains admin-only and behind the hosted certification allowlist.

## Follow-up work

Frontend: a "Package source code" step, and governance notes on the plan page.
