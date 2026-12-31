# test978 — Release 4 control-plane database restore drill

Date: 2026-12-31
Execution type: real AWS control-plane recovery drill; no customer workload mutation.
Region: `us-east-1`
Source cluster: `davdeploy`
Restore target: `davdeploy-control-plane-restore-drill`
Restore instance: `davdeploy-control-plane-restore-drill-1`

## Purpose and boundary

Exercise the documented Aurora point-in-time restore process against the control-plane database, compare a bounded integrity fingerprint, and record observed recovery-point lag and recovery time. This single drill does not establish a service guarantee or prove interrupted customer deployment recovery.

## Commands and status

- `scripts/control-plane-aurora-restore-drill.sh preflight` — passed; source was available, encrypted, private, Aurora Serverless v2, and had Data API enabled.
- First `scripts/control-plane-aurora-restore-drill.sh restore-drill` attempt — stopped before the restore API call when the source returned `DatabaseResumingException`; the restore cluster and instance were then verified absent.
- The script now has a bounded retry for that exact auto-resume error. The retry attempt is pending the PR CI check.
- On success, the script records a mode-`0600` JSON report at `/tmp/davdeploy-control-plane-restore-evidence.json`.
- AWS identity was verified through the configured `ai-platform-pilot-key` profile. Account identifiers and source fingerprints are omitted from this public evidence.

## Results

Pending terminal result. RTO, latest-restorable-time lag, and fingerprint match will be recorded after the retry completes.

## Resources and cleanup

The named restore cluster and instance do not currently exist. If the retry creates them, they will remain after the drill for review. Do not claim cleanup or delete them without explicit approval for these exact resource names in the current conversation. No customer resources were created or modified.

## Limitations

The source data fingerprint compares schema version and bounded row counts/digests for selected control-plane tables. It is not a complete application-level acceptance test. The result covers only the control-plane database restore path.
