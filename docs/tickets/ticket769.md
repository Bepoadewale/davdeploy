# ticket769: destroy plans for an applied Nova revision through the same review, preflight and approval

PR: https://github.com/Bepoadewale/davdeploy/pull/769
Branch: `feat/nova-destroy-plan`

## Problem / goal

Gate 6 (teardown) needs a saved destroy plan for an applied workload. #767 taught the apply runner to prepare and verify a teardown for a destroy-only plan, but nothing could produce one: the only destroy endpoint was a local dry run.

## Current repo state

- `main` after #768.

## Research / references used

- `generated_plan_policy.py`: deletes yield the `destructive_change_requires_review` finding, and deleted resources must carry DavDeploy's ownership tags (`before`), so a destroy can only remove owned resources.

## Work planned for the PR

- `POST …/generated-plan-runs` accepts `mode: "destroy"`, allowed only when this exact revision has a completed (`APPLIED_*`) apply. The request binds `plan_mode = "destroy"` only in that case, so existing apply-plan digests are unchanged.
- The runner refuses any other `plan_mode` value, and passes `-destroy` to `terraform plan`. A destroy plan requires the isolated remote state.
- Review, pricing, permission preflight, approval and apply are unchanged; the apply runner's gate 6 recognizes the destroy-only plan.
- OpenAPI updated.

## Acceptance criteria

- [x] Tests: a destroy without an earlier apply is refused; an unknown mode is refused; destroy and apply are distinct requests; the runner binds and refuses modes; `-destroy` is passed and requires remote state.
- [ ] PR-head CI passes.
- [ ] Hosted gate 6 on the certification workload.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,716 passed), `make lint`, `pyright` and `make openapi-check`.

## Evidence files produced

- `contracts/openapi-v1.json`
- `docs/tickets/ticket769.md`

## Boundaries

- Still only a plan: deleting anything takes the same approval and protected apply as any other change.

## Follow-up work

- Run gate 6 on the certification workload and add its calls to the permission contract.
