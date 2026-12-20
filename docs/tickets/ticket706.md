# ticket706

PR: #706
Branch: `docs/record-lambda-deployment-evidence`

## Problem / goal

Update the environment-size and event-source permission tickets with the actual protected deployment outcomes and read-only AWS verification.

## Current repo state

PR #704 reduced Lambda environment maps and PR #705 fixed the apply role's worker event mapping permission. Both were merged. The first apply attempt was partially successful and failed at the event mapping; a later policy update and protected apply completed successfully.

## Research / references used

- PR #704 and #705 tickets, merged code, and GitHub Actions runs.
- Operations-bootstrap PID monitor registry and apply log.
- AWS read-only Lambda, event-source mapping, Aurora cluster, and cluster-parameter queries.

## Work planned for the PR

- Record the applied Lambda environment sizes and function update states.
- Record the operations-bootstrap policy application, protected serverless plan/apply, migration result, worker mapping state, and database timeout.
- Correct the predecessor tickets' stale unverified statuses.

## Acceptance criteria

- [x] API and worker each report 3,660 key/value bytes; migration reports 274 bytes.
- [x] All three Lambda functions are Active and their updates are Successful.
- [x] Worker event source mapping is Enabled.
- [x] Aurora is available with `idle_session_timeout=900000` applied dynamically.
- [x] Protected apply completed with zero additions, nine updates, zero destructions, and successful migration verification.
- [x] Required GitHub Actions checks pass.

## Acceptance status

Operational deployment, read-only verification, and all eight required GitHub Actions checks are complete. This PR only records evidence; customer workload acceptance was not run.

## Tests / validation performed

- `terraform -chdir=infrastructure/terraform/serverless-control-plane fmt -check` — passed.
- `terraform -chdir=infrastructure/terraform/terraform-operations-bootstrap fmt -check` — passed.
- `gh run watch 50622388354 --interval 120 --exit-status --compact` — protected plan passed.
- `gh run watch 50622887362 --interval 120 --exit-status --compact` — protected apply passed, including migration verification.
- `gh pr checks 706 --watch --interval 120` — all eight required GitHub Actions checks passed.
- AWS read-only CLI checks — confirmed Lambda byte counts and states, worker mapping Enabled, Aurora available, and idle timeout `900000`.
- Local test suites were not run; GitHub CI will validate this documentation PR.

## Evidence files produced

- Plan run `50622388354`.
- Apply run `50622887362`.
- Initial partial apply run `50618774049` documenting the event mapping access denial.
- Operations-bootstrap monitor record `event-source-705-operations-bootstrap`.

## Boundaries

This records infrastructure deployment evidence. It does not claim that a customer workload was deployed or accepted.

## Follow-up work

Continue the separate customer workload acceptance gates.
