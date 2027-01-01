# ticket995: let the container blueprint's full add-on set pass plan policy

PR: #995
Branch: full-container-composition

## Problem / goal
The pinned fitness-backend asks for a container with PostgreSQL, a cache, sign-in, private uploads and a worker. #968 offered and compiled that set, but its hosted plan (run e0dd74b2) was refused with 12 policy codes. No test planned it for real.

## Current repo state
- Real-plan fixtures covered sign-in with PostgreSQL and a cache, but no worker or uploads.

## Research / references used
- A local `terraform plan` (AWS provider 6.75.0) of each add-on combination, then the full plan policy. It reproduced all 12 hosted codes.

## Work planned for the PR
- Ownership tagging kept none of the compiler's two runtime role tags. It now keeps exactly those on IAM roles.
- The upload and database-secret checks required a Terraform reference to the role. The renderer writes the role's literal name, as the Polly check already expects, so they now check that name instead.
- The worker's database endpoint and secret-ARN parameters now have the cache parameter's treatment: they may be plain String, their computed values may be unknown, and their exact shape is checked.
- The uploads grant and the worker's database-secret read are proved exactly by the container checks, so the general IAM rules skip them only when they match exactly.
- Provider v6's computed SSE-S3 fields are accepted when the algorithm is AES256.
- The uploads TLS deny now lets AWS services through, as every other bucket's does.
- UPLOADS_BUCKET_NAME is a system name, which customers already can't set.
- The worker's secrets are sorted by name, matching how the provider reports them.
- Uploads without a worker get the workload boundary.

## Acceptance criteria
- The real full-composition plan leaves only reviews.
- Each exemption still refuses anything outside its exact shape.

## Acceptance status
Met in tests; the live deploy follows.

## Tests / validation performed
- tests/test_container_full_composition.py: 11 cases. 6 fail on main; the other 5 check refusals main already makes.
- Full suite: 3780 passed. make lint: passed.
- Local plans of five add-on combinations: all REVIEW_REQUIRED.

## Evidence files produced
- tests/fixtures/container-full (a real plan, its proposal, configuration and untagged records).

## Boundaries
- Policy and blueprint only. The review summary's service list is separate work.

## Follow-up work
- Deploy the pinned fitness-backend composition live.
