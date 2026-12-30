# PR #964 — declared container runtime permissions

## Goal

Allow a supported container workload to request a narrowly allowlisted AWS runtime action, record that action in the pinned image binding, and show the exact task-role permission in the deterministic plan.

## Current state

- Container plans currently omit an application task role unless the image declares a background worker.
- The worker role is restricted to its SQS queue and cannot call Amazon Polly.
- `fitness-backend` uses Polly for spoken encouragement, so its container image cannot run that feature under the existing role contract.

## References

- `apps/api/src/davdeploy/container_image_archive.py`
- `apps/api/src/davdeploy/nova_container_blueprint.py`
- `apps/api/src/davdeploy/generated_plan_container_policy.py`
- Coordinated source workload PR: `Bepoadewale/fitness-backend#1`

## Planned work

- Define one allowlisted image capability for `polly:SynthesizeSpeech` and bind it to the image digest.
- Create a task role only when a declared runtime capability or worker requires it.
- Render exact queue and Polly policy statements and reject extra actions, resources or role bindings.
- Document the charge implication and the explicit plan review boundary.

## Acceptance criteria

- An image without runtime capabilities receives no application task role.
- A Polly-declaring image receives only `polly:SynthesizeSpeech` on `Resource: "*"`.
- Worker queue permissions remain scoped to the workload queue; Polly permission composes without widening them.
- The generated-plan policy rejects forged labels, unrecognized capability values, extra actions, broader resources and unexpected roles.
- Hosted CI passes on the final candidate.

## Validation

- Hosted pull-request CI; no local test suite.

## Evidence

- To be recorded after hosted CI completes.

## Boundaries

- This capability allows speech synthesis at runtime and can incur AWS usage charges. It does not create an AWS resource or authorize plan approval, apply, or teardown.
- The user must review the exact saved plan before customer infrastructure is applied.

## Follow-up

- Use the declared capability in the coordinated fitness workload container image, then verify the hosted build and review-only plan before any apply.
