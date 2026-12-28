# test843 — fix: the inline apply ceiling exempts the cache's ElastiCache and SSM actions (role profile v19)

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `7b3cd9e3dabc02b99d1364cb8403a11826b52748` (merge of `fix/ceiling-cache-services` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #843's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `pytest -q`: 3065 passed, including a check that no cache-variant probe action falls under the inline Deny.
- `make lint`: passed.
- `pyright`: 0 errors.

## Observed result

- Hosted preflight `PERMISSION_GAP`: 15 `explicitDeny` decisions, such as `elasticache:CreateServerlessCache` on `serverlesscache:davdeploy-96115da3c45423a4f448-cache`.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted preflight passing follows the template publish and stack update.
