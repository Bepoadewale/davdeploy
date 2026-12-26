# ticket851: bind the custom-domain decision into the plan request

PR: https://github.com/Bepoadewale/davdeploy/pull/851
Branch: `feat/custom-domain-plan-binding`

## Problem / goal
#850 decided at compile time whether a static website attaches its custom domain. But plan requests are deduplicated by their request digest. Once the customer publishes the validation record, asking for a new plan on the same approved revision returned the first run, so the domain could never be attached without a new commit. Teardown also needs the certificate in its proposal; otherwise its trusted apply scope has no ACM access.

## Current repo state
- The request document binds the revision, permission versions, plan mode and source build, but not the domain decision.
- `_nova_blueprint_context` re-checked DNS at compile time.

## Research / references used
- `request_generated_plan_run`: deduplication by `request_sha256` per revision.
- `nova_plan_codebuild._validate_input_document`: the exact request field set, extended per optional binding.

## Work planned for the PR
- `_bind_custom_domain` records `{"hostname", "attach"}` in the request document for apply and destroy plans when the revision has a custom domain. The decision uses the stored state and public DNS at request time.
- The compile uses `bound_custom_domain(request_document)` instead of re-checking.
- The plan runner admits `custom_domain` only in that exact, valid shape.

## Acceptance criteria
- Publishing the validation record makes the next plan a new request that attaches the hostname.
- A revision without a custom domain binds nothing.
- The runner rejects a malformed binding.

## Acceptance status
Met locally. The hosted test follows.

## Tests / validation performed
- `tests/test_static_site_custom_domain.py::test_publishing_the_record_makes_the_next_plan_a_new_request`.
- `tests/test_nova_plan_codebuild.py::test_a_plan_request_may_bind_only_a_well_formed_custom_domain_decision`.
- Full suite: 3105 passed. `make lint`, `pyright` and `openapi-check` are clean.

## Evidence files produced
None.

## Boundaries
The decision only moves from "request" to "attach" when public DNS answers the exact validation value; an attached domain stays attached.

## Follow-up work
Run the hosted custom-domain cycle with `calc.davdeploy.tech`.
