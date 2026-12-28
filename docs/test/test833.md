# test833 — fix: approve an auto-paused Aurora cluster without the Data API

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `23faf21b014e6d239bfb00ecbc8901335ffa92cc` (merge of `fix/aurora-autopause-approval` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #833's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `pytest -q`: 2995 passed.
- `make lint`: passed.
- `pyright`: 0 errors.
- A local reproduction with the #831 plan fixture failed before the fix (`_aurora_evidence_matches_usage`) and passes after it.

## Observed result

Hosted approve answered `409 generated plan pricing is stale, incomplete, over budget, or mismatched`, while the artifact showed pricing COMPLETE and `approval_allowed: true`.

## Teardown

No teardown recorded in the PR.

## Final boundary

The hosted approval is retried after this deploys.
