# ticket842: trusted blueprint scope for worker, cache and partial teardowns; container add-ons are one service

PR: https://github.com/Bepoadewale/davdeploy/pull/842
Branch: `fix/container-addons-not-multi-service`

## Problem / goal
The hosted runs showed three faults.
1. **The plan scope ignored the proposal.** The runner chose the apply scope only from what the plan changes. A teardown retry of the container + PostgreSQL app, where every resource but the network had been deleted, got the serverless PostgreSQL scope. The control plane recomputed the container scope from the trusted proposal, and the result was refused: `PLAN_RESULT_RECONCILIATION_REQUIRED`, "Nova result manifest differs from verified run evidence".
2. **The recomputation dropped two flags.** The control plane's recomputation had no worker or cache flags. Every worker (#838) and cache (#839) plan would have been refused the same way.
3. **Web + worker + cache counted as several services.** A containerized web app with its own worker and a cache was marked multi-service, by the model or by the "more than one capability" rule. No profile was viable: "managed application profile cannot satisfy the requested workload shape".

## Current repo state
- `_trusted_blueprint_flags` returns only relational, container and container_database.
- `_build_blueprint_apply_access_policy` ignores any flags in its scope.

## Research / references used
- The result manifest of plan build `davdeploy-nova-plan-only:0b4269ce-…` reports the Lambda/RDS session (`lambda:*`, `rds:*`, `apigateway:*`) for the container proposal, with 5 deletes.
- Intent response for the worker + cache prompt: `{"containerized": true, "event_driven": true, "multi_service": true, "capability_requirements": ["cache", "jobs"]}`.

## Work planned for the PR
- `proposal_blueprint_flags`: one function, used by both the runner and the control plane, gives relational, container, container_database, container_worker and container_cache from the trusted proposal's resource types.
- The runner passes those flags. The scope builder combines them with what it detects in the plan changes, so the vetted shape checks still run.
- A container's database, cache and job worker are add-ons of its one service, not further services. The managed profile accepts a container whose only second process is its own worker.

## Acceptance criteria
- For every container variant (web, PostgreSQL and worker, each with and without a cache), the runner's scope equals the control plane's recomputation.
- A teardown that only deletes network resources keeps the container + PostgreSQL scope.
- A containerized app with jobs and a cache, marked multi-service, plans on the managed profile.

## Acceptance status
Met in tests. The hosted teardown and worker cycle follow the deploy.

## Tests / validation performed
- `pytest -q`: 3062 passed.
- `make lint`, `pyright` and `openapi-check`: passed.

## Evidence files produced
None.

## Boundaries
- A non-containerized app with several capabilities is still multi-service, as before.

## Follow-up work
- Retry the container + PostgreSQL teardown; run the worker + cache hosted cycle.
