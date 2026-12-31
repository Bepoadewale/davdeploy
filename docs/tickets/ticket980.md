# ticket980 — plan the verified Polly speech capability

PR: https://github.com/Bepoadewale/davdeploy/pull/980
Branch: `feat/polly-speech-planning-capability`

## Problem / goal

The fitness-backend workload requests Polly text-to-speech alongside its API,
database, cache, identity, uploads and worker. The intent path could classify
specific speech synthesis as generic media, and the planning capability matrix
did not permit the narrow speech capability already implemented by the
container blueprint. Add planning support only for the verified ECS image
capability; keep generic media unsupported.

## Current repo state

- The image archive verifier accepts only the `polly-synthesize-speech` runtime
  capability.
- The container blueprint grants only `polly:SynthesizeSpeech` when that
  verified image label is present, and reports Polly usage as separately
  metered.
- The intent path locally recognizes Polly and text-to-speech, but planner
  profile gating and regression coverage were incomplete.
- A prior customer request for the complete fitness-backend stack was denied
  before profile selection. This PR adds code and CI coverage; it does not prove
  a new hosted customer request succeeds.

## Research / references used

- `apps/api/src/davdeploy/intent.py` — explicit prompt capability extraction.
- `apps/api/src/davdeploy/blueprint_capabilities.py` — shared profile capability
  matrix.
- `apps/api/src/davdeploy/nova_container_blueprint.py` and
  `container_image_archive.py` — verified image capability and bounded IAM.
- `docs/test/test977.md` — prior hosted compatibility denial and boundary.
- `fitness-backend` main branch — customer-declared Polly runtime label.

## Work planned for the PR

- Keep explicit Polly speech requests classified as `speech_synthesis` even if
  Nova returns the broader `media` label.
- Allow the capability only through the verified ECS container profile and
  require the immutable image to declare the supported runtime label.
- Add regression coverage for capability routing, intent narrowing and image
  verification; document the supported boundary and pricing exclusion.

## Acceptance criteria

| Criterion | Status |
|---|---|
| Explicit Polly text-to-speech is represented as the narrow speech capability. | Implemented; CI pending |
| ECS accepts the capability only with a verified image label; other profiles reject it. | Implemented; CI pending |
| Generic video/media and unrelated Polly actions remain unsupported. | Existing guards retained; CI pending |
| Customer-facing architecture documentation states scope and metering boundary. | Implemented |
| Required GitHub Actions checks pass. | Pending |
| Fresh hosted planning request reaches a valid plan. | Unverified; requires active subscription entitlement |

## Acceptance status

Implementation and regression tests are prepared. CI has not yet run against
the completed candidate. Hosted customer planning remains unverified because
the workspace trial is expired.

## Tests / validation performed

- Added tests for capability matrix/profile selection, Polly intent narrowing,
  and verified image enforcement.
- `git diff --check` — pending on final candidate.
- No local test suite or AWS request was run; required code checks will run in
  GitHub Actions.

## Evidence files produced

- `tests/test_blueprint_capabilities.py`
- `tests/test_nova_intent.py`
- `tests/test_container_web_service_blueprint.py`
- `docs/architecture/adapter-catalogue.md`
- `docs/test/test980.md`

## Boundaries

- Polly permissions remain limited to `polly:SynthesizeSpeech` and require the
  verified image runtime label.
- Polly metered usage remains excluded from infrastructure estimates.
- Do not claim support for generic media, other Polly operations, or a live
  customer deployment based on these CI checks.
- Do not change trial entitlement or approve/apply customer infrastructure.

## Follow-up work

- After the customer workspace has an active entitlement, make one fresh
  review-only hosted planning request for the pinned fitness-backend revision
  and record the full supported or rejected capability set.
