# test978 — Release 4 control-plane database restore drill

Date: 2026-12-31
Execution type: real AWS control-plane recovery drill; no customer workload mutation.
Customer repository: Not applicable; control-plane database restore only.
Commit: restore script and contract-test change `2eaa72f8` (PR #978 candidate).
AWS account: Redacted from this public evidence file.
AWS region: `us-east-1`

## Resources created

No restore target currently exists. The first attempt stopped before calling the restore API. A retry will use the fixed, tagged target `davdeploy-control-plane-restore-drill` and instance `davdeploy-control-plane-restore-drill-1`.

## Commands executed

- `scripts/control-plane-aurora-restore-drill.sh preflight` — passed; source was available, encrypted, private, Aurora Serverless v2, and had Data API enabled.
- First `scripts/control-plane-aurora-restore-drill.sh restore-drill` attempt — stopped before the restore API call when the source returned `DatabaseResumingException`; the restore cluster and instance were then verified absent.
- Second attempt — the bounded resume retry completed the source fingerprint; AWS then rejected `--no-publicly-accessible` on cluster restore. Read-only checks confirmed both target names were still absent.
- The private-access flag is now on the DB instance creation call. A fresh restore attempt is pending final CI.
- On success, the script records a mode-`0600` JSON report at `/tmp/davdeploy-control-plane-restore-evidence.json`.
- AWS identity was verified through the configured `ai-platform-pilot-key` profile. Account identifiers and source fingerprints are omitted from this public evidence.
- `bash -n scripts/control-plane-aurora-restore-drill.sh` — passed.
- `git diff --check` — passed.
- GitHub Actions run `52901494048` — cloud-contracts, policy, Terraform security, secrets, and supply-chain passed. Python, local-e2e, and docs-conventions failed because the ticket/evidence files lacked required headings; the headings are corrected.
- GitHub Actions run `52902641916` — Python, local-e2e, cloud-contracts, policy, Terraform security, secrets, and supply-chain passed. Docs-conventions failed because the synchronize event carried a PR description without its required verification-report section; the current description includes it.
- GitHub Actions run `52903485832` — all checks passed for the retry and RPO-refresh candidate before the API flag was moved.
- Final GitHub Actions checks — pending on the API-flag adjustment.

## Observed result

No restore target has been created. The bounded retry handled the auto-resume response, but AWS rejected an unsupported cluster-level private-access flag. The script now uses that flag on DB instance creation. RTO, recovery-point lag, and fingerprint match remain unverified.

## Teardown

No restore resources exist to remove. If the retry creates the named cluster and instance, they will remain for review; do not claim cleanup or delete them without explicit approval for these exact resource names in the current conversation.

## Final boundary

This drill covers the control-plane database restore path only. It does not prove customer workload recovery, complete data export/deletion, customer offboarding, or a recovery service guarantee. No customer repository, customer account, or customer workload was changed.
