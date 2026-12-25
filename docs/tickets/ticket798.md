# ticket798: the bounded apply window covers an Aurora create or delete

PR: https://github.com/Bepoadewale/davdeploy/pull/798
Branch: `fix/apply-window-covers-aurora`

## Problem / goal

The hosted PostgreSQL teardown failed with `APPLY_BUILD_FAILED` after the S3, Lambda, IAM and API resources and the writer were gone. The runner kills `terraform apply` after 720 s. Deleting an Aurora writer and cluster with a final snapshot takes longer than that: the cluster was still `deleting` when the build ended. The create path took about 9 of the 12 minutes. The brokered customer credentials (900 s) and state credentials (25 min) could not cover a longer bound.

## Current repo state

`main` at `bade78b` (PR #797).

## Research / references used

- Apply build `02d6a0b2`: `terraform apply` started at 15:51 UTC, and the build failed at 16:03:44.
- Only the cluster, subnet group, security group and VPC remained, with the cluster still `deleting`.
- CloudTrail shows no denials.

## Work planned for the PR

- `APPLY_TIMEOUT_SECONDS`: 720 → 2,700.
- The broker issues the apply session for 3,600 s, which is the customer role's `MaxSessionDuration`. The health session stays at 900 s.
- State credentials are issued for 3,600 s.
- The client-side TTL caps go to 61 minutes, so each client accepts what its broker issues.
- The runner still refuses to mutate unless both credentials outlast the bound plus 30 s.

## Acceptance criteria

- [x] A test ties the bounds together from broker to runner.
- [x] Fixtures that asserted the old lifetimes are updated.
- [x] Suite, lint and pyright pass.

## Acceptance status

Met locally. The hosted teardown and the certification follow the deploy.

## Tests / validation performed

`pytest`: 2,768 passed.

## Evidence files produced

None.

## Boundaries

Apply timing and credential lifetimes only. The plan-only runner keeps its 15-minute credentials.

## Follow-up work

Finish the interrupted teardown, then the full certification cycle.
