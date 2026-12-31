# ticket978 — Release 4 isolated database restore evidence

PR: https://github.com/Bepoadewale/davdeploy/pull/978
Branch: `docs/r4-restore-drill-evidence`

## Problem / goal

Complete Release 4 task B9 by running the isolated Aurora point-in-time restore drill, recording measured recovery results, and updating readiness status without claiming broader recovery coverage.

## Current repo state

- Release 4 implementation is merged in backend PR #958 and frontend PR #139.
- Read-only preflight passed on 2026-12-31 using the configured AWS CLI profile in `us-east-1`.
- The first attempt stopped before resource creation on Aurora's `DatabaseResumingException`; a later attempt exposed an unsupported placement for the private-access flag. Both failures were corrected before a successful restore.
- The tagged restore cluster and private instance are available, encrypted, and Data API enabled. The source and restored integrity fingerprints match.
- CloudTrail records the restore request at `2026-12-31T05:05:00Z`; the restore event records the selected recovery point at `05:01:46.166Z`. Matching integrity was verified at `05:28:29Z` (RPO lag 193 seconds; end-to-end RTO 1,409 seconds).
- The exact restore cluster and instance remain in AWS pending owner-approved cleanup. No customer workload or customer AWS account is involved.

## Research / references used

- `docs/PAID_CUSTOMER_READINESS.md` — Release 4 scope and exit evidence.
- `docs/status/paid-readiness-release-4.md` — current Release 4 evidence and remaining gates.
- `scripts/control-plane-aurora-restore-drill.sh` — guarded restore and read-only integrity verification.
- `tests/test_control_plane_aurora_restore_drill.py` — script contract coverage.

## Work planned for the PR

- Record the source scope, AWS operation, measured RTO/RPO, integrity result, and retained-resource status in `docs/test/test978.md`.
- Update the Release 4 evidence summary with only the B9 result established by the drill.
- Keep interrupted deployment recovery, customer export/deletion, customer access revocation, and actionable incident routing open until separately demonstrated.
- Keep the restored target pending owner-approved cleanup.

## Acceptance criteria

| Criterion | Status |
|---|---|
| Read-only preflight confirms the source is eligible. | Met |
| Aurora auto-resume retry is bounded and private access is configured on instance creation. | Met |
| Separate restore target is created from the latest available recovery point. | Met; target retained |
| Restored integrity fingerprint matches source. | Met |
| Measured recovery time and recovery-point lag are recorded without overstating guarantees. | Met; 1,409-second RTO and 193-second RPO |
| AWS scope and retained restore resources are documented. | Met |
| Release 4 summary keeps unrelated recovery/offboarding gates open. | Met |
| Final GitHub Actions checks pass on the final candidate. | Pending |

## Acceptance status

The B9 restore experiment passed with a matching fingerprint and measured RTO/RPO. The final evidence and read-only verification changes still require GitHub Actions checks. The retained target needs owner-approved cleanup. Other Release 4 exits remain open.

## Tests / validation performed

- Read-only AWS restore preflight — passed.
- Two failed attempts stopped safely before creating a target; the successful attempt created the tagged isolated restore target.
- `scripts/control-plane-aurora-restore-drill.sh verify-existing` — passed twice; fingerprints matched without returning database values, credential values, secret identifiers, or digests.
- Read-only AWS resource checks — cluster and instance available, encrypted, and private; Data API and RDS-managed credentials active.
- AWS CloudTrail and RDS restore events — successful request and selected restore point confirmed.
- `bash -n scripts/control-plane-aurora-restore-drill.sh` — passed.
- `git diff --check` — passed before the final evidence edits.
- GitHub Actions run `52904949625` — all required checks passed for the preceding script candidate. Final evidence changes require a fresh CI run.
- Earlier runs `52901494048` and `52902641916` exposed missing ticket/evidence headings and a missing PR verification-report section; those documentation issues were corrected and the later full run passed.
- No local test suite was run, following the owner preference.

## Evidence files produced

- `docs/test/test978.md` — measured restore evidence.
- `docs/status/paid-readiness-release4-restore.md` — focused B9 summary.
- `docs/status/paid-readiness-release-4.md` — Release 4 status and remaining gates.

## Boundaries

- This is control-plane database recovery evidence, not customer workload recovery.
- No customer account, subscription, customer data, or customer workload was changed.
- The restore target remains. Do not delete it without approval for these exact AWS resources in the current conversation.
- RTO/RPO observed in one drill are measurements, not service guarantees.

## Follow-up work

- Obtain explicit approval to remove the exact retained restore cluster and instance after the evidence is reviewed.
- Complete the other Release 4 operational exits independently.
