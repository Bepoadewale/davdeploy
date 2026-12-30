# ticket964 — declared container runtime permissions

PR: https://github.com/Bepoadewale/davdeploy/pull/964
Branch: codex/container-polly-runtime

## Problem / goal

Allow a supported container workload to request a narrowly allowlisted AWS runtime action, record that action in the pinned image binding, and show the exact task-role permission in the deterministic plan.

## Current repo state

- Container plans currently omit an application task role unless the image declares a background worker.
- The worker role is restricted to its SQS queue and cannot call Amazon Polly.
- `fitness-backend` uses Polly for spoken encouragement, so its container image cannot run that feature under the existing role contract.

## Research / references used

- `apps/api/src/davdeploy/container_image_archive.py`
- `apps/api/src/davdeploy/nova_container_blueprint.py`
- `apps/api/src/davdeploy/generated_plan_container_policy.py`
- Coordinated source workload PR: `Bepoadewale/fitness-backend#1`

## Work planned for the PR

- The image verifier accepts only the `polly-synthesize-speech` capability in `tech.davdeploy.runtime-capabilities`, then carries that verified value through the durable build receipt and image binding.
- A task role is created only for a worker or a verified runtime capability.
- The task policy grants only `polly:SynthesizeSpeech`; the shared workload boundary allows that action only for a role tagged with the verified capability.
- Worker SQS access remains an exact separate statement scoped to the workload queue.
- Plan review explicitly calls out Polly usage charges, which are excluded from the infrastructure estimate.

## Acceptance criteria

- An image without runtime capabilities receives no application task role.
- A Polly-declaring image receives only `polly:SynthesizeSpeech` on `Resource: "*"`.
- Worker queue permissions remain scoped to the workload queue; Polly permission composes without widening them.
- The image verifier rejects malformed or unrecognized capability values, and the generated-plan policy rejects runtime permissions absent from the trusted image binding and rejects extra actions or unexpected roles.
- Hosted CI passes on the final candidate.

## Acceptance status

- Met: the allowlisted image capability and scoped Polly role grant were merged.
- Not met: merged-main CI exposed proposal-contract and test expectation regressions; this PR records the historical result and the follow-up fixes them.

## Tests / validation performed

- Hosted pull-request CI; no local test suite.

## Evidence files produced

- Hosted `nova-contracts` CI passed for commit `3c0cccc1`: [run 52716421563](https://github.com/Bepoadewale/davdeploy/actions/runs/52716421563).
- The other workflow jobs were skipped by their path filters; no AWS resources were created or changed by this PR.
- The coordinated fitness image now declares the capability, but the source PR still needs its new hosted CI run and the authenticated review-only workload plan.

## Boundaries

- This capability allows speech synthesis at runtime and can incur AWS usage charges. It does not create an AWS resource or authorize plan approval, apply, or teardown.
- The tag condition on the shared workload boundary means an untagged application role cannot use Polly even if it is attached to that boundary.
- The user must review the exact saved plan before customer infrastructure is applied.

## Follow-up work

- The coordinated fitness-backend PR #1 now includes Cognito authentication and bounded Polly usage (5 calls per user per minute, 100 calls app-wide per day). Its CI packaging check passed; a hosted image build and review-only plan are still required before any apply.
