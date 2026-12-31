# Paid readiness Release 4 evidence

Updated: 2026-12-31

Release 4 covers backend recovery, monitoring, data lifecycle and offboarding (B8–B12, BD5, BD6, BD9) with frontend teardown and request-status work (F10, F15).

## Candidate

- Backend PR: [#958](https://github.com/Bepoadewale/davdeploy/pull/958)
- Latest full-CI candidate: `504e94e9`.
- Paired frontend PR: [davdeploy-frontend#139](https://github.com/Bepoadewale/davdeploy-frontend/pull/139), currently at `e76b8d5`.

## Verification

- Hosted targeted backend contracts, lifecycle integration, Terraform and blueprint validation, lint/complexity and OpenAPI checks passed on an earlier candidate (`ee6705eb`).
- The first full backend run found five regression classes: deletion result counts, a Secrets Manager test double, durable worker test doubles, absent-export response shape, and Terraform formatting. The candidate includes fixes for all five.
- Full hosted CI run [52677315066](https://github.com/Bepoadewale/davdeploy/actions/runs/52677315066) passed all checks for backend candidate `5a278ab1`.
- Full hosted CI run [52678369083](https://github.com/Bepoadewale/davdeploy/actions/runs/52678369083) passed all checks for the current candidate `76456fda`.
- Full hosted CI run [52679593823](https://github.com/Bepoadewale/davdeploy/actions/runs/52679593823) passed all checks for evidence candidate `ad3f745e`.
- Full hosted CI run [52680770680](https://github.com/Bepoadewale/davdeploy/actions/runs/52680770680) passed all checks for candidate `73dfea89`.
- Full hosted CI run [52681887499](https://github.com/Bepoadewale/davdeploy/actions/runs/52681887499) passed all checks for evidence candidate `504e94e9`.
- Earlier run `52675454307` exposed an order-dependent lifecycle assertion when two requests shared a timestamp. The test now checks membership and descending timestamps, allowing ties.
- Frontend full CI run [52675921939](https://github.com/Bepoadewale/davdeploy-frontend/actions/runs/52675921939) passed all checks for candidate `e76b8d5`.
- Isolated Aurora restore drill completed under PR #978. The source and restored
  database integrity fingerprints matched. Measured recovery-point lag was 193
  seconds; end-to-end restore and verification took 1,409 seconds. See
  [test978](../test/test978.md). Its tagged restore cluster and instance were
  deleted in the cleanup follow-up, with independent absence checks recorded in
  [test983](../test/test983.md).
- The read-only hosted environment canary passed in run
  [52920701453](https://github.com/Bepoadewale/davdeploy/actions/runs/52920701453).
  The owner workspace billing API still reports an expired beta trial; no fresh
  customer planning request was made.
- No customer workload, customer export/deletion request, customer access
  revocation, or incident-routing drill was run.

## Remaining exit evidence

Release 4's code checks pass. Keep the release open until the following are demonstrated with authorized hosted evidence:

- Recovery from an interrupted deployment and partial cloud changes.
- Customer data export/deletion completion, including the exact retained-resource inventory.
- Revocation of customer AWS and source-control access.
- Actionable incident routing and secret-safe operator evidence.
