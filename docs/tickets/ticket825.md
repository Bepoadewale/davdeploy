# ticket825: rebuild a static website plan's apply scope from trusted inputs

PR: https://github.com/Bepoadewale/davdeploy/pull/825
Branch: `fix/static-site-trusted-apply-scope`

## Problem / goal
The first hosted static website plan (calculator-github-test 97c2ca6) built successfully but stopped at
`PLAN_RESULT_RECONCILIATION_REQUIRED`: "Nova result manifest differs from verified run evidence". The control plane keeps a
runner-reported apply scope only when it recomputes the same policy from trusted inputs. That
recomputation knew only the relational and container flags, so it rebuilt the static site scope as
UNAVAILABLE and the manifests differed.

## Current repo state
`_trusted_apply_access_fields` takes `relational` and `container`, both derived from the trusted proposal.

## Research / references used
Hosted plan run for revision 88673f37 (static site, env fd605bde).

## Work planned for the PR
Add `static_site`, derived from the trusted proposal by `publishes_static_site`, and pass it to `BlueprintApplyScope`.

## Acceptance criteria
A READY static site scope is kept only when the proposal publishes the blueprint's site.

## Acceptance status
Met in unit tests; hosted re-plan follows the deploy.

## Tests / validation performed
- `test_a_static_site_scope_is_rebuilt_only_when_the_proposal_publishes_a_site`.
- Full suite: 2943 passed.
- Lint and pyright.

## Evidence files produced
None.

## Boundaries
No policy change.

## Follow-up work
Hosted deploy, update and teardown.
