# Paid readiness Release 4 evidence

Updated: 2026-12-30

Release 4 covers backend recovery, monitoring, data lifecycle and offboarding (B8–B12, BD5, BD6, BD9) with frontend teardown and request-status work (F10, F15).

## Candidate

- Backend PR: [#958](https://github.com/Bepoadewale/davdeploy/pull/958)
- Current source candidate: `62b6c04f`; a deterministic-order assertion fix is being added after the hosted run below exposed a flaky tie case.
- Paired frontend PR: [davdeploy-frontend#139](https://github.com/Bepoadewale/davdeploy-frontend/pull/139), currently at `e76b8d5`.

## Verification

- Hosted targeted backend contracts, lifecycle integration, Terraform and blueprint validation, lint/complexity and OpenAPI checks passed on an earlier candidate (`ee6705eb`).
- The first full backend run found five regression classes: deletion result counts, a Secrets Manager test double, durable worker test doubles, absent-export response shape, and Terraform formatting. The candidate includes fixes for all five.
- Full hosted CI run [52675976265](https://github.com/Bepoadewale/davdeploy/actions/runs/52675976265) passed all checks for backend candidate `62b6c04f`.
- The earlier run `52675454307` exposed an order-dependent lifecycle assertion when two requests shared a timestamp. The test now checks membership and descending timestamps, allowing ties; the updated source candidate still needs hosted CI.
- Frontend full CI run [52675921939](https://github.com/Bepoadewale/davdeploy-frontend/actions/runs/52675921939) passed all checks for candidate `e76b8d5`.
- No local test suite, AWS mutation, customer workload, restore drill, offboarding action or incident drill was run.

## Remaining exit evidence

Release 4 remains open until the candidate's hosted checks pass and the following are demonstrated with authorized hosted evidence:

- Recovery from interrupted deployment and partial cloud changes.
- An isolated database restore with measured recovery results.
- Customer data export/deletion completion, including the exact retained-resource inventory.
- Revocation of customer AWS and source-control access.
- Actionable incident routing and secret-safe operator evidence.
