# ticket744: reconcile exact-plan apply builds from their CodeBuild event ARN

PR: https://github.com/Bepoadewale/davdeploy/pull/744
Branch: `fix/apply-build-event-arn`

## Problem / goal

Apply build `davdeploy-nova-saved-plan-apply:b637bb4f…` finished FAILED. The completion rule fired and delivered the event to the worker queue (Invocations=1, FailedInvocations=0), yet run 46acbdf9 stayed `BUILD_STARTED`.

CodeBuild events carry the build ARN (`arn:aws:codebuild:…:build/<project>:<uuid>`). The apply dispatcher's `describe_build` accepts only `<project>:<uuid>` and raised ValueError, so the reconciler returned False and dropped the event. A replayed event confirmed this. The plan reconciler already normalises with `rsplit("/", 1)[-1]`.

The runner also logs only a generic failure line, which hid the failing stage.

## Current repo state

- `main` at `33f9f58` (after #743).

## Research / references used

- EventBridge rule metrics, the SQS queue and DLQ, and the replayed event.
- `reconcile_generated_plan_build` (plan path normalisation).

## Work planned for the PR

- `reconcile_generated_plan_apply_build` normalises an event ARN to the bare build ID.
- `nova_apply_codebuild.main` includes the error's fixed-string stage in its failure line.
- The existing reconcile test now passes the ARN form. It fails without the fix.

## Acceptance criteria

- [x] The test fails before the fix and passes after; the full suite passes.
- [ ] PR-head CI passes.
- [ ] After deploy, replaying the event moves run 46acbdf9 out of `BUILD_STARTED`.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q`, `make lint` and `pyright` pass.

## Evidence files produced

- `docs/tickets/ticket744.md`

## Boundaries

- Every NovaApplyBuildError message is a literal string; I checked by grep. Nothing from the customer workspace is logged.

## Follow-up work

- Find why build b637bb4f failed, using the new log line on the next attempt.
