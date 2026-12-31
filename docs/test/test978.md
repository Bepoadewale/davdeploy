# test978 — Release 4 control-plane database restore drill

Date: 2026-12-31
Execution type: real AWS control-plane recovery drill; no customer workload mutation.
Customer repository: Not applicable; control-plane database restore only.
Commit: PR #978 candidate; final commit recorded after CI.
AWS account: Redacted from this public evidence file.
AWS region: `us-east-1`

## Resources created

- Aurora cluster: `davdeploy-control-plane-restore-drill`
- Aurora instance: `davdeploy-control-plane-restore-drill-1`
- Both are tagged `Project=davdeploy`, `Scope=control-plane`, `Purpose=restore-drill`.
- At verification, the cluster and instance were available, storage was encrypted, the instance was private, and the Data API and RDS-managed credentials were active.
- The restore cluster and instance remain in AWS. They were not deleted.

## Commands executed

- Read-only `preflight` passed against the source Aurora PostgreSQL Serverless v2 cluster.
- The first restore attempt stopped before resource creation when Aurora returned `DatabaseResumingException` for its auto-paused source. The script now retries that specific response with a bounded wait.
- A later attempt passed the source fingerprint, then AWS rejected the private-access flag on the cluster restore call. AWS read-only checks confirmed that attempt created no restore target. The flag was moved to database-instance creation.
- The successful restore created the tagged cluster from the latest restorable point. The database instance was created private. The restored cluster then received RDS-managed credentials and the Data API through their supported APIs.
- `scripts/control-plane-aurora-restore-drill.sh verify-existing` — passed twice; source and restore integrity fingerprints matched. The command returned no database values, credential values, secret identifiers, or fingerprint digests.
- AWS CloudTrail records the successful point-in-time restore request at `2026-12-31T05:05:00Z`. The cluster event records the selected restore point as `2026-12-31T05:01:46.166Z`.
- Final read-only resource checks confirmed cluster and instance are available, encrypted, private, and Data API enabled.
- `bash -n scripts/control-plane-aurora-restore-drill.sh` — passed.
- `git diff --check` — passed before final CI.
- GitHub Actions full run `52904949625` — all required jobs passed for the preceding candidate; the current verification-command and evidence updates require a fresh run.

## Observed result

- Integrity: **match** across schema version and stable-ID digests/counts for organizations, users, projects, plans, generated runs, audit events, support tickets, and data-lifecycle requests.
- Recovery point objective (RPO), measured from the restore request to AWS's recorded point in time: **193 seconds**.
- End-to-end recovery time objective (RTO), from the successful restore request at `05:05:00Z` through a verified matching integrity fingerprint at `05:28:29Z`: **1,409 seconds (23 minutes 29 seconds)**. This includes readiness correction and verification work in this drill; it is an observed result, not a service guarantee.
- The restore point was selected using AWS `LatestRestorableTime`. No application records or database values were returned to the operator; comparison was performed on bounded fingerprints.

## Teardown

The isolated cluster and instance remain for review and incur AWS charges while present. Do not delete them without the owner's explicit approval for these exact resources in the current conversation. The cluster uses an RDS-managed master secret; its value was never retrieved.

## Final boundary

This drill verifies a control-plane database restore only. It does not prove recovery from interrupted customer deployments, customer data export/deletion completion, access revocation, customer workload recovery, or a recovery service guarantee. No customer repository, customer account, or customer workload was changed.
