# test887 — Page apply build lookup past 100 builds

Date: 2026-12-27

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `fc800c9142261f63e997bc11bd880e5e724d7b6b` (merge of `fix/apply-build-lookup-pages` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #887's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `aws codebuild list-builds-for-project`: 101 apply builds; the plan project has 128 and no sortOrder.

## Observed result

- CloudTrail (davdeploy-worker): `ListBuildsForProject InvalidInputException Sort order can't be specified when passing a nextToken.` at 01:14:32 and 01:15:11 UTC, the two failed dispatches.

## Teardown

No teardown recorded in the PR.

## Final boundary

- Hosted dispatch after deploy.
