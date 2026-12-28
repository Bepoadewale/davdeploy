# test880 — Plan again when asked to deploy a revision whose plan no longer applies

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `f0911659c4875cd61dc38c9da24dd895d8e599c9` (merge of `fix/replan-stale-plan-request` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #880's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3231 passed. `make lint` is clean.

## Observed result

- Redeploy after teardown b7cd2a65 (DESTROYED_VERIFIED): `deploy artifact apply {'create_count': 3, ...} blockers ['ALREADY_APPROVED']`, then the old apply c84f0d0a was returned.

## Teardown

- After a verified teardown, asking to deploy the same revision again returned the earlier plan run, already approved and applied. The request dedupes to that run because nothing in it changed.
- [x] New test: same plan while the deployment stands; fresh QUEUED plan with reason DEPLOYMENT_TORN_DOWN after teardown
- [ ] Hosted Kubernetes redeploy after teardown
- Redeploy after teardown b7cd2a65 (DESTROYED_VERIFIED): `deploy artifact apply {'create_count': 3, ...} blockers ['ALREADY_APPROVED']`, then the old apply c84f0d0a was returned.

## Final boundary

- The hosted redeploy follows this PR's deploy.
