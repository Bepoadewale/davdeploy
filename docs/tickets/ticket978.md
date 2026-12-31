# ticket978 — Release 4 isolated database restore evidence

PR: https://github.com/Bepoadewale/davdeploy/pull/978
Branch: `docs/r4-restore-drill-evidence`

## Problem / goal

Complete Release 4 task B9 by running the documented isolated Aurora point-in-time restore drill, recording measured recovery results, and updating the shared readiness status without claiming broader recovery coverage.

## Current repo state

- Release 4 implementation is merged in backend PR #958 and frontend PR #139.
- `docs/status/paid-readiness-release-4.md` says no restore drill has been run.
- `scripts/control-plane-aurora-restore-drill.sh` provides read-only preflight, restore, fingerprint comparison, and separately gated cleanup operations.
- Read-only preflight passed on 2026-12-31 using the configured `ai-platform-pilot-key` AWS CLI profile in `us-east-1`.
- The first restore attempt stopped before creating any restore resources when Aurora returned `DatabaseResumingException` for the auto-paused source cluster. A read-only check confirmed neither fixed restore target exists.
- The drill script now retries only that transient resume error for a bounded period; other Data API failures still stop immediately.
- A fresh restore attempt is pending the PR CI check for this retry fix. No customer workload or customer AWS account is involved.

## Research / references used

- `docs/PAID_CUSTOMER_READINESS.md` — Release 4 scope and exit evidence.
- `docs/status/paid-readiness-release-4.md` — current Release 4 evidence and remaining gates.
- `scripts/control-plane-aurora-restore-drill.sh` — guarded restore procedure and measured report format.
- `tests/test_control_plane_aurora_restore_drill.py` — script contract coverage.

## Work planned for the PR

- Record source scope, exact AWS operation, restore point, measured RTO/RPO, integrity result, and artifact location in `docs/test/test978.md`.
- Update the Release 4 evidence summary with only the B9 result established by the drill.
- Keep recovery from interrupted deployments, customer export/deletion, customer access revocation, and actionable incident routing open until separately demonstrated.
- Keep the restored target until its exact cleanup is reviewed and explicitly approved by the owner.

## Acceptance criteria

| Criterion | Status |
|---|---|
| Read-only preflight confirms the source is eligible. | Met |
| The script retries Aurora auto-resume with a bounded wait, fails other errors immediately, and refreshes the RPO basis after resume. | Implemented; final hosted CI pending |
| A separate restore target is created from the latest available recovery point. | Pending |
| Restored database integrity fingerprint matches the source. | Pending |
| Measured recovery time and recovery-point lag are recorded without overstating guarantees. | Pending |
| Exact AWS scope and any retained restore resources are documented. | Pending |
| The Release 4 summary keeps unrelated recovery/offboarding gates open. | Pending |

## Acceptance status

The read-only preflight passed. The restore attempt currently stops before resource creation on Aurora's auto-resume error. The script has a bounded retry fix; hosted validation and a successful measured restore remain pending.

## Tests / validation performed

- Read-only AWS restore preflight — passed on 2026-12-31.
- Initial restore operation — stopped before resource creation on `DatabaseResumingException`; both fixed target names were verified absent.
- `bash -n scripts/control-plane-aurora-restore-drill.sh` — passed.
- `git diff --check` — passed.
- Restore operation after retry fix — pending CI and rerun.
- GitHub Actions run `52901494048` — cloud-contracts, policy, Terraform security, secrets and supply-chain passed. Python, local-e2e and docs-conventions failed because the ticket/evidence files lacked required headings; corrected headings are in the final candidate.
- `bash -n scripts/control-plane-aurora-restore-drill.sh` and `git diff --check` — passed.
- No local test suite was run, following the owner preference. Final GitHub Actions required checks — pending after the corrected evidence files are pushed.
- GitHub Actions run `52902641916` — Python, local-e2e, cloud-contracts, policy, Terraform security, secrets, and supply-chain passed. Docs-conventions failed because that synchronize event carried the earlier PR body without the required verification-report heading. The PR body now has the required report sections; a new branch update will trigger the final gate.

## Evidence files produced

- `docs/test/test978.md` — restore drill evidence (to be completed after the operation).
- `docs/status/paid-readiness-release4-restore.md` — focused Release 4 B9 summary.
- `docs/status/paid-readiness-release-4.md` — Release 4 exit status.

## Boundaries

- This is a control-plane database recovery drill, not a customer workload deployment.
- Do not change the source cluster, customer accounts, workspace subscription, or customer data.
- The restore target is intentionally retained after verification. Do not delete it without explicit approval for these exact AWS resource names in the current conversation.
- RTO/RPO observed in one drill are measurements, not service guarantees.

## Follow-up work

- Obtain explicit approval to remove the exact retained restore cluster and instance after the evidence is reviewed.
- Complete the other Release 4 operational exits independently.
