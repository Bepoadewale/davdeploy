# Development workflow for hosted Nova acceptance

This workflow applies to AI agents, engineers, and developers working toward the
hosted Nova customer workload acceptance gates. It is designed to reduce
avoidable release and hosted-run cycles while preserving the customer and
infrastructure safety boundaries.

## 1. Batch related fixes into one candidate

- Collect findings from the current hosted run, logs, code review, and
  read-only diagnostics before deciding what to change.
- Group fixes by root cause and make one reviewable candidate PR for the related
  changes. Add regression coverage and safe diagnostics to that candidate.
- Let required GitHub CI validate the complete candidate. After merge and the
  protected release, submit one fresh hosted acceptance request for that
  candidate. Do not release after each small finding or repeat an unchanged
  request to see whether it passes.
- If the hosted request fails, capture its run ID and safe diagnostics, identify
  the full set of actionable causes, and batch those fixes into the next
  candidate before releasing again.

## 2. Preflight with read-only checks

Before the single hosted request for a candidate, check available configuration
and access evidence without changing cloud state or invoking the model directly:

- Confirm the intended region, model or inference profile, and deployed runtime
  configuration match the candidate.
- Confirm the inference profile is active and use IAM simulation or equivalent
  read-only policy inspection to check the workload role's required
  `bedrock:InvokeModel` permission.
- Check available quota, service health, network/configuration prerequisites,
  and relevant CloudWatch metrics or logs. Record what each source can and
  cannot establish; for example, IAM simulation does not prove a live provider
  request will succeed.
- Do not send a direct Bedrock probe. The one hosted acceptance request is the
  provider invocation for that candidate.
- If a known prerequisite is missing, fix it before spending the hosted
  request. If an unavailable signal cannot be checked in advance, record that
  limitation and proceed only when the remaining preflight is clean.
- Use the repository's authenticated `ProductApiClient` or CLI for hosted API
  preflight and status checks. Generic HTTP clients can be rejected by
  Cloudflare browser-signature protection even when the saved CLI session is
  valid; confirm API authentication with the supported client before treating
  a transport-level 403 as an account or token failure.

## Paid-readiness plan smoke

After a release is deployed and the read-only hosted environment canary passes,
prepare one representative customer-plan revision in `SUBMITTED` state. Sign in
with `davdeploy auth login`, then run `uv run davdeploy-hosted-plan-smoke` with
that revision ID, a release-candidate idempotency key, and the required
`PLAN_ONLY_HOSTED_SMOKE` confirmation. The command reuses the signed-in Keychain
session, requests one Nova plan, and waits for its review-only artifact. It
never approves, applies, or destroys a plan.

```sh
uv run davdeploy-hosted-plan-smoke \
  --revision-id <submitted-revision-uuid> \
  --idempotency-key <stable-key-for-this-release-candidate> \
  --confirmation PLAN_ONLY_HOSTED_SMOKE
```

Reuse the same idempotency key if the request times out or its result is
uncertain. Inspect the reported run before attempting any further request; do
not start another plan for the same candidate. Hosted planning can incur model
and build charges even though it makes no customer infrastructure changes.

## 3. Use one watcher per long-running run

- Start exactly one watcher for each GitHub Actions, deployment, Terraform, or
  hosted API run. Record the run ID or request ID, candidate commit, watcher,
  and relevant log/evidence location.
- Follow repository polling intervals: GitHub Actions at 120 seconds,
  Terraform mutation monitors at 300 seconds, and hosted API runs at 60
  seconds. Do not launch duplicate status checks while the watcher is active.
- While waiting, prepare only independent, read-only or otherwise safe next
  steps: review the candidate diff, inspect known API schemas, prepare the
  next command, or collect existing logs. Do not overlap Terraform mutations
  against the same root or state, and do not start a second hosted request.
- When the watcher finishes, use its terminal result as the source of truth,
  then update the PR ticket and acceptance evidence before moving to the next
  gate.
- If a protected GitHub deployment remains active beyond its configured job
  timeout, inspect that exact run's pending deployments. A required environment
  approval can keep the job queued while logs remain unavailable; resolve that
  gate only under the established authorization and never dispatch a duplicate
  Terraform mutation.

## 4. Validation and customer boundary

- For the active Nova hosted acceptance goal, follow the owner's instruction:
  do not run local test suites. Use required GitHub CI and the authorized
  hosted acceptance gate for validation. This project-specific preference
  overrides generic local-test guidance while it remains in force.
- Keep the workflow PR-only. Record findings, fixes, validation, run IDs,
  limitations, and follow-up checks in the PR-numbered ticket and any required
  customer workload evidence file.
- Approve, apply or destroy a customer plan only with the owner's explicit
  authorization for that run, and never widen a workload's scope to get it
  through. Every live certification run ends in a teardown to
  `DESTROYED_VERIFIED`, so it leaves no paid resources behind unless the owner
  asks to keep them.
- Test new broker sessions, or any change to a session-name condition, in a
  second customer account as well as in `654654474502`. Same-account trust
  hides missing broker permissions (#888).
