# ticket983 — record restore-drill cleanup and current gates

PR: https://github.com/Bepoadewale/davdeploy/pull/983
Branch: `docs/record-restore-cleanup`

## Problem / goal

The Release 4 restore target was retained after its successful drill and was
still accruing database charges. The owner authorized cleanup in this
conversation. Remove only the fixed, tagged restore-drill cluster and instance,
record independent absence checks, and fix the cleanup script's empty-argument
array failure under macOS Bash with nounset enabled.

## Current repo state

- The restore cluster `davdeploy-control-plane-restore-drill` and instance
  `davdeploy-control-plane-restore-drill-1` were available and carried all
  three expected tags: `Project=davdeploy`, `Scope=control-plane`, and
  `Purpose=restore-drill`.
- The earlier successful restore evidence remains in `docs/test/test978.md`;
  that historical record states the resources existed at the time of its check.
- The hosted environment canary passed in run `52920701453`.
- A read-only subscription query still reports an expired beta trial, so no
  hosted planning request has been retried.

## Research / references used

- `docs/test/test978.md` — successful restore drill and recorded resource tags.
- `scripts/control-plane-aurora-restore-drill.sh` — exact-tag cleanup guard.
- `tests/test_control_plane_aurora_restore_drill.py` — existing script contract
  coverage.
- AWS read-only `describe` results — verified exact resource identity and tags
  before cleanup, then verified cluster, instance, snapshots, automated backups
  and restore-drill-tagged secrets absent afterward.
- Hosted canary run [52920701453](https://github.com/Bepoadewale/davdeploy/actions/runs/52920701453).

## Work planned for the PR

- Record the exact restore-target cleanup and post-cleanup absence checks in a
  new evidence record, preserving #978 as a historical record.
- Update the central readiness and Release 4 status documents so they no longer
  claim the temporary resources are still present.
- Initialize the AWS CLI argument array with a harmless global option so an
  unset `AWS_PROFILE` does not trigger Bash's `set -u` empty-array failure.
- Add regression coverage that keeps the cleanup flag and nonempty argument
  array contract and optional profile propagation visible to CI.
- Record the fresh canary and still-expired entitlement, without retrying
  customer planning.

## Acceptance criteria

| Criterion | Status |
|---|---|
| Only the fixed restore-drill cluster and instance are targeted, after exact tags are verified. | Met; cleanup script completed |
| Cluster, instance, snapshots, automated backups and tagged restore secret are absent. | Met; independent read-only checks |
| Bash nounset no longer fails when no AWS profile is supplied. | Met; run 52950758442 |
| Readiness documents show cleanup and the live customer gates accurately. | Met; run 52950758442 |
| No hosted customer plan or unrelated AWS resource is changed. | Met |
| Required GitHub Actions checks pass. | Met; all eight checks passed in run 52950758442 |

## Acceptance status

The exact temporary restore target has been removed and independently checked
absent. The cleanup-script portability fix and documentation update passed all
eight required checks in run
[52950758442](https://github.com/Bepoadewale/davdeploy/actions/runs/52950758442).
Customer acceptance remains blocked by expired entitlement and absent pilot
evidence.

## Tests / validation performed

- AWS CLI identity matched the expected account before querying the two exact
  restore-drill identifiers.
- The first cleanup invocation stopped before any AWS operation because Bash
  nounset rejected an empty optional-argument array. No resource was changed by
  that invocation.
- Reran the repository cleanup script with the configured default profile; it
  verified exact tags, deleted the instance with automated-backup cleanup,
  deleted the cluster without a final snapshot, and completed its waiters.
- Independent post-cleanup checks returned `DBInstanceNotFound` and
  `DBClusterNotFoundFault`; cluster/instance snapshot queries, automated-backup
  queries and restore-drill-tagged secret queries returned empty results.
- Read-only hosted environment canary run `52920701453` — passed.
- Full GitHub Actions run
  [52950758442](https://github.com/Bepoadewale/davdeploy/actions/runs/52950758442)
  — all eight checks passed on the cleanup/script-fix candidate.
- Read-only billing API query — plan `beta`, state `TRIAL`, trial end
  `2026-11-15T15:30:22.928Z`.
- `git diff --check` — passed.
- `bash -n scripts/control-plane-aurora-restore-drill.sh` — passed.
- No local test suite or new hosted customer request was run.

## Evidence files produced

- `docs/test/test983.md`
- `docs/PAID_CUSTOMER_READINESS.md`
- `docs/status/paid-readiness-release-4.md`
- `scripts/control-plane-aurora-restore-drill.sh`
- `tests/test_control_plane_aurora_restore_drill.py`

## Boundaries

- Only the fixed tagged restore-drill cluster and instance were removed.
- The live control-plane database, customer resources, subscription, and
  customer data were not modified.
- Do not retry hosted customer planning until the entitlement is active.
- The restore measurements prove the recorded drill only; other Release 4 live
  recovery/offboarding evidence remains open.

## Follow-up work

- After active entitlement is confirmed, make one fresh review-only hosted
  request for the pinned `fitness-backend` source.
- Keep the Release 4 live customer/operator gates open until separately
  demonstrated.
