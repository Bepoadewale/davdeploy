# test983 — restore-drill cleanup and current gate check

Date: 2026-12-31
Execution type: Real AWS cleanup of a tagged control-plane restore drill; read-only hosted canary and subscription query; full GitHub Actions CI; no customer workload mutation.
Customer repository: Not applicable; no customer workload was run.
Commit: Candidate `73465c63` (full CI passed); evidence refresh follows that candidate.
AWS account: Redacted from this public evidence file; expected account identity was verified before cleanup.
AWS region: `us-east-1`

## Resources created

None. The pre-existing isolated restore-drill cluster
`davdeploy-control-plane-restore-drill` and instance
`davdeploy-control-plane-restore-drill-1` were removed. Their tags matched
`Project=davdeploy`, `Scope=control-plane`, and `Purpose=restore-drill` before
cleanup.

## Commands executed

- Read-only caller-identity check — matched the expected account.
- Initial repository cleanup-script invocation stopped before making any AWS
  call because macOS Bash with nounset rejected expansion of an empty optional
  argument array; no AWS resource changed during that failed invocation.
- Repository cleanup script was rerun with the configured AWS profile. It
  verified the target tags, deleted the instance with automated-backup cleanup,
  deleted the cluster without a final snapshot, and waited for both removals.
- Independent read-only verification returned `DBInstanceNotFound` and
  `DBClusterNotFoundFault`. DB instance/cluster snapshot, automated backup and
  restore-drill-tagged secret queries returned no results.
- Hosted environment canary run
  [52920701453](https://github.com/Bepoadewale/davdeploy/actions/runs/52920701453)
  — passed.
- Read-only `GET /api/v1/billing/subscription` — `beta`, `TRIAL`, trial end
  `2026-11-15T15:30:22.928Z`.
- `git diff --check` — passed.
- `bash -n scripts/control-plane-aurora-restore-drill.sh` — passed.
- Full GitHub Actions run
  [52950758442](https://github.com/Bepoadewale/davdeploy/actions/runs/52950758442)
  — all eight checks passed, including Python and local integration suites.
- No local test suite and no hosted customer plan request were run.

## Observed result

The temporary restore target and associated snapshots, automated backups and
restore-drill-tagged secrets are absent. The restore drill's measured integrity,
RPO and RTO remain in historical evidence [test978](test978.md); this cleanup
does not change those results. Full required CI passed on the cleanup candidate.

The fixed read-only environment canary passed, while the workspace entitlement
remains expired. No customer plan, build, approval, deployment or customer
resource was created.

## Teardown

The exact tagged restore-drill instance and cluster were deleted using the
repository cleanup guard. No other database or customer resource was targeted.

## Final boundary

This operation cleaned up the isolated Release 4 test target only. It did not
change the live control-plane database, entitlement, customer data, or customer
infrastructure. Release 4 and the eight-release goal remain open pending their
separate live acceptance evidence.
