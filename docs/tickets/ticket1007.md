# ticket1007: teardown removes or reports resources its state never recorded

PR: #1007
Branch: teardown-sweeps-unrecorded

## Problem / goal
The B8 drill's teardown was certified DESTROYED_VERIFIED, but an HTTP API (`davdeploy-de07441419ec2803c2e1-http`, eu-west-1) survived it. An interrupted apply had created that API without recording it in the state. API Gateway accepts a second API with the same name, so nothing refused the duplicate, and the destroy removes only what the state records.

## Current repo state
- plan_adoption imports unrecorded resources into apply plans only.
- The teardown verifier probes only recorded resources.

## Research / references used
- Tested live: Terraform ignores `import` blocks in a destroy plan ("No changes").
- The apply session already allows the lookups adoption uses, and `apigateway:DELETE` on tagged APIs.

## Work planned for the PR
- `teardown_sweep.py`:
  - Before the destroy, list each planned top-level resource of an adoptable type whose literal, tenant-named identity the state does not record, plus every planned HTTP API.
  - After the destroy, delete each HTTP API with the planned name and this deployment's tag, and record it as `removed`.
  - Report any other resource with the planned name and this deployment's tag as a `NOT_IN_STATE` survivor, so the teardown is incomplete.
  - Leave a resource without the tag alone.
- The teardown record validator and the customer outcome accept `removed`, `NOT_IN_STATE`, the `http_api` kind and Lambda log groups.

## Acceptance criteria
- An unrecorded, tagged duplicate API is deleted, and the teardown stays verified.
- Another deployment's API, or an untagged one, is never touched.
- An unrecorded tagged resource of any other type makes the teardown incomplete.

## Acceptance status
Met in tests. The live drill follows deploy.

## Tests / validation performed
- `tests/test_teardown_sweep.py`: 5 cases, including the apply build's wiring. They need the new module, so they cannot pass on main.
- Full suite: 3801 passed. `make lint` and the doc check passed.

## Evidence files produced
None.

## Boundaries
- Only literal, tenant-named planned identities carrying the planned project tag.
- The apply session is unchanged.

## Follow-up work
- Deletion of unrecorded resources other than HTTP APIs (they hold data, so they are reported instead).
