# ticket1000: give the full container composition an apply scope and a complete estimate

PR: #1000
Branch: full-composition-apply-scope

## Problem / goal
After #995, the live hosted plan of the pinned fitness-backend (run 277f681f: PostgreSQL, cache, sign-in, uploads, worker and Polly) passed policy with 43 creates, but the artifact was blocked. It had no apply scope (customer_apply_access UNAVAILABLE) and incomplete pricing (s3_usage_assumptions_missing).

## Current repo state
- The apply scope refused any IAM resource in a container plan with a database ("mixes the relational and container blueprints"), and knew only the cache's worker parameter.
- Uploads without a worker had no IAM types or grant.
- The uploads bucket had no default usage bounds.

## Research / references used
- Plan run 277f681f's manifest: planning_boundary approval_allowed false; pricing findings.
- Local builds of the apply access for the full, full-with-Polly and uploads-only real plans.

## Work planned for the PR
- A container with a database may change its task role and role policies, and nothing else in IAM.
- The worker's database endpoint and secret-ARN parameters are in scope by their exact names.
- Uploads bring the task role, its grant and the tenant role pattern, with or without a worker.
- The uploads bucket gets DavDeploy's usage bounds when the customer set none.

## Acceptance criteria
- The full composition's apply session policy builds within 2,048 bytes.
- A parameter named outside the worker's names gets no scope.
- The uploads bucket is priced.

## Acceptance status
Met in tests and in local builds; the live deploy follows.

## Tests / validation performed
- tests/test_container_full_composition.py: 3 new cases, 2 failing on main. Full suite: 3785 passed. make lint: passed.
- Local apply access: full 2,012 bytes; full with Polly 2,012 bytes; uploads only 1,980 bytes.

## Evidence files produced
- None.

## Boundaries
- Session policy and pricing defaults. The customer stack is unchanged: its apply role already allows SSM on davdeploy-* parameters and boundary-limited tenant roles.

## Follow-up work
- At the pinned request's $250 budget, the estimate's high end (Aurora up to 2 ACU, the cache up to its data limit) still exceeds the ceiling, which is correctly refused.
