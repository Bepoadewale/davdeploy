# ticket982 — fix Polly intent normalization regression

PR: https://github.com/Bepoadewale/davdeploy/pull/982
Branch: `fix/polly-intent-regression`

## Problem / goal

The full CI run for readiness PR #981 exercised tests skipped by #980's
Nova-contract-only check. It found two regressions from the Polly capability
change: intent normalization called `discard` on a list, and the single-service
add-on contract test had not been updated to include the new bounded speech
capability. Fix both without broadening supported Polly operations.

## Current repo state

- #980 merged explicit Polly intent detection and classifies the capability as
  a single-container add-on.
- The full #981 CI run failed in `test_explicit_polly_speech_request_stays_narrow_when_nova_says_media`
  because `_safe_capabilities` returns a list.
- A second assertion still expected the pre-#980 add-on set.
- No hosted customer planning request or AWS workload was created by #981.

## Research / references used

- CI run [52915704096](https://github.com/Bepoadewale/davdeploy/actions/runs/52915704096)
  — full Python and local integration checks exposed the regressions.
- `apps/api/src/davdeploy/intent.py` — typed capability normalization.
- `tests/test_nova_intent.py` — explicit Polly request normalization regression.
- `tests/test_container_worker_blueprint.py` — single-service add-on contract.
- `docs/tickets/ticket980.md` — bounded Polly support and its acceptance boundary.

## Work planned for the PR

- Convert model-derived capabilities to a set before locally removing the broad
  `media` capability.
- Update the add-on contract expectation to include `speech_synthesis`.
- Verify a generic video request retains `media` and is not narrowed to Polly.
- Run the complete required GitHub CI matrix; do not use local test suites.

## Acceptance criteria

| Criterion | Status |
|---|---|
| Polly text-to-speech normalization succeeds when Nova proposes `media`. | Met; run 52916841903 passed |
| Single-service add-on contract covers the bounded speech capability. | Met; run 52916841903 passed |
| Generic media remains unenabled by the Polly-specific request. | Met; run 52916841903 passed |
| Full required GitHub Actions checks pass. | Met; run 52916841903 passed |
| Hosted full customer workload is certified. | Not claimed; entitlement remains expired |

## Acceptance status

The two CI-discovered regressions have focused fixes and regression coverage.
Full required CI passed in run [52916841903](https://github.com/Bepoadewale/davdeploy/actions/runs/52916841903).
Hosted workload certification remains separate and unverified.

## Tests / validation performed

- `git diff --check` — passed.
- Full CI run [52915704096](https://github.com/Bepoadewale/davdeploy/actions/runs/52915704096)
  failed with the two documented assertions; this PR fixes both.
- Full CI run [52916841903](https://github.com/Bepoadewale/davdeploy/actions/runs/52916841903)
  passed all eight checks on the final implementation candidate.
- No local test suite or hosted customer request was run.

## Evidence files produced

- `docs/test/test982.md`
- `tests/test_nova_intent.py` (regression coverage from #980, exercised by this
  PR's full CI)
- `tests/test_container_worker_blueprint.py`

## Boundaries

- Keep Polly access limited to `polly:SynthesizeSpeech` and the verified image
  runtime label.
- Do not enable generic media/video capabilities through a Polly request.
- Do not retry hosted planning while the workspace entitlement is expired.

## Follow-up work

- Rebase readiness PR #981 onto the merge of this fix and rerun its full checks.
- After entitlement is active, make one fresh review-only hosted request for the
  pinned fitness-backend revision.
