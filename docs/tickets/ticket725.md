# ticket725 — bind a stable state environment to customer review targets

PR: https://github.com/Bepoadewale/davdeploy/pull/725
Branch: `fix/customer-review-state-environment`

## Problem / goal

After #724 the hosted Nova request reached a validated proposal (gate 1): run `68809ec9`, `proposal_sha256` `35de3b3a…`.

The plan-only runner then failed closed with `STATE_BOOTSTRAP_FAILED`:
- The API Gateway access log shows `POST /api/v1/terraform-state/credentials` → 409.
- `issue_terraform_state_credentials` requires `target.environment_id`. Remote Terraform state is scoped by organization, project, environment, account and region.
- `create_customer_plan_review` never set it. The only `Environment` creation was the local-fixture `execute` path.

So no review-created revision could produce a saved plan with remote state enabled.

## Current repo state

- `main` at `84ee913`.

## Research / references used

- `runner_credentials.issue_terraform_state_credentials` and `_require_state_environment`.
- `terraform_state_scope_digest`.
- `/aws/apigateway/davdeploy` access log (status 409).

## Work planned for the PR

- `_customer_target_environment`: for a review with a connection, bind one `Environment` per project, connection, region and environment type, and reuse it across revisions so the state scope stays stable.
  - Created `PLANNED`, with `desired_state.state_binding` and no execution job.
  - Audited as `environment.bound_for_customer_plan`.
- The revision target carries `environment_id`.
- The generated-plan review test fixture now derives its ownership scope from the bound target.

## Acceptance criteria

- [x] A connected review binds a project environment, a later revision reuses it, and no job is queued.
- [ ] PR-head CI passes.
- [ ] Hosted rerun passes state bootstrap (after deploy, with a new revision).

## Acceptance status

- Met: verified locally. Pending: CI and the hosted rerun.

## Tests / validation performed

- `pytest -q` — full suite passed. `make lint` and `pyright` — passed.

## Evidence files produced

- `docs/tickets/ticket725.md`

## Boundaries

- No worker selects environments by state.
- The environment shows in listings as `PLANNED`.
- Revisions created before this change keep no binding. They need a new review.

## Follow-up work

- Gates 5 and 6 can attach health and teardown to this environment.
