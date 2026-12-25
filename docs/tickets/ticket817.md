# ticket817: bind each plan request to the source package it plans

PR: https://github.com/Bepoadewale/davdeploy/pull/817
Branch: `fix/plan-binds-source-build`

## Problem / goal
A customer pushes a new commit, packages it, and asks for a plan. DavDeploy
returned the earlier plan, made from the old package. The plan request
document did not name the packaging run, so the same revision always had the
same request digest. In the hosted container update (fitness-backend 5950ff8),
the 5-create plan for the earlier image came back already approved.

## Current repo state
Plan requests were deduplicated by revision digest plus permission versions.
The planner picked the newest package at generation time.

## Research / references used
`request_generated_plan_run`, `_verified_nova_source_artifact` and the
runner's `_validate_input_document`.

## Work planned for the PR
- **Request binding.** A plan request binds `source_artifact_run_id`, the
  revision's newest successful package. A new package is therefore a new
  request.
- **Planning.** The planner resolves exactly that build.
- **Runner.** The runner accepts the field only as a canonical UUID equal to
  the verified binding's run.
- **Unchanged.** Revisions without a package (Postgres, plain Terraform) keep
  their request digests.

## Acceptance criteria
- The same package with a new idempotency key returns the same run.
- A new package returns a new run that names the new build.

## Acceptance status
Met in tests. Hosted verification follows the deploy.

## Tests / validation performed
- Full suite: 2868 passed.
- Lint, pyright, openapi-check.

## Evidence files produced
None.

## Boundaries
No migration: the field lives in the stored request document.

## Follow-up work
Finish the hosted container update and teardown.
