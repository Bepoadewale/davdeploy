# test978 — Release 4 control-plane database restore drill

Date: 2026-12-31
Execution type: real AWS control-plane recovery drill; no customer workload mutation.
Customer repository: Not applicable; control-plane database restore only.
Commit: restore script and contract-test change `dbf13b10` (PR #978 candidate).
AWS account: Redacted from this public evidence file.
AWS region: `us-east-1`

## Resources created

No restore target currently exists. The first attempt stopped before calling the restore API. A retry will use the fixed, tagged target `davdeploy-control-plane-restore-drill` and instance `davdeploy-control-plane-restore-drill-1`.

## Commands executed

- `scripts/control-plane-aurora-restore-drill.sh preflight` — passed; source was available, encrypted, private, Aurora Serverless v2, and had Data API enabled.
- First `scripts/control-plane-aurora-restore-drill.sh restore-drill` attempt — stopped before the restore API call when the source returned `DatabaseResumingException`; the restore cluster and instance were then verified absent.
- The script now has a bounded retry for that exact auto-resume error. The retry attempt is pending the required CI result.
- On success, the script records a mode-`0600` JSON report at `/tmp/davdeploy-control-plane-restore-evidence.json`.
- AWS identity was verified through the configured `ai-platform-pilot-key` profile. Account identifiers and source fingerprints are omitted from this public evidence.
- `bash -n scripts/control-plane-aurora-restore-drill.sh` — passed.
- `git diff --check` — passed.
- GitHub Actions run `52901494048` — cloud-contracts, policy, Terraform security, secrets, and supply-chain passed. Python, local-e2e, and docs-conventions failed because the ticket/evidence files lacked required headings; the headings are corrected.
- GitHub Actions run `52902641916` — Python, local-e2e, cloud-contracts, policy, Terraform security, secrets, and supply-chain passed. Docs-conventions failed because the synchronize event carried a PR description without its required verification-report section; the current description includes it.
- Final GitHub Actions checks — pending on the next synchronize event.

## Observed result

No restore has completed yet. The script retries that exact auto-resume error for a bounded interval, fails other database errors immediately, then refreshes the source's latest-restorable timestamp immediately before measuring RPO. RTO, recovery-point lag, and fingerprint match will be recorded after the retry completes.

## Teardown

No restore resources exist to remove. If the retry creates the named cluster and instance, they will remain for review; do not claim cleanup or delete them without explicit approval for these exact resource names in the current conversation.

## Final boundary

This drill covers the control-plane database restore path only. It does not prove customer workload recovery, complete data export/deletion, customer offboarding, or a recovery service guarantee. No customer repository, customer account, or customer workload was changed.
