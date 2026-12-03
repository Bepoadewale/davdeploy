# ticket645 — repair Nova v94 secret binding and failure diagnostics

Branch: `fix/nova-v94-diagnostics-645`
PR: bootstrap draft

## Problem / goal

One post-v94 hosted plan-only request failed with safe feedback for a malformed
RDS secret consumer and a generic `provider_unavailable` result. Batch the
related deterministic compiler and diagnostic fixes into one candidate, then
release and make one fresh plan-only request.

## Current repo state

- Backend main is `59db447fc4435bae38d8978e0753b59585039d30` (PR #644).
- The #643 provider-category path is deployed in the control plane.
- Hosted run `6125cf85-6645-40c5-92bf-42f7048e0e07` is terminal FAILED and must
  not be retried. Its safe feedback and read-only evidence are recorded in the
  private Nova status ledger and will be summarized in `docs/test/test645.md`.
- No artifact, costed plan, policy result, or customer workload action exists.

## Research / references used

- Owner's hosted-acceptance batching, read-only preflight, one-watcher, and
  no-local-testing instructions in this session.
- `docs/DEVELOPMENT_WORKFLOW.md` and root `AGENTS.md`.
- Current secret binding normalizer in `apps/api/src/davdeploy/terraform_generation.py`.
- Safe gateway and generated-run diagnostic flow in `model_gateway.py`,
  `terraform_generation.py`, and `service.py`.
- Hosted v94 failure diagnostics and Bedrock metrics recorded in
  `DAVDEPLOY_NOVA_GOAL_STATUS.md`.

## Work planned for the PR

- Distinguish malformed structured responses and bounded generation timeouts
  from actual provider failures; keep `provider_error_category` only for
  classified AWS SDK/transport errors and never persist raw provider text.
- [x] Batch a narrowly scoped repair for the exact typed RDS managed-secret
  binding: trusted code discards a model-authored policy only on the role-policy
  resource explicitly selected by the valid binding, then compiles its fixed
  least-privilege grant; it canonicalizes the bound cluster output and Lambda
  environment reference and strips unsupported secret outputs from unrelated
  resource types.
- [x] Add regression coverage, advance the generation identity to v94, and add
  the PR-numbered hosted result evidence file.
- Use required GitHub CI only; do not run local test suites.

## Acceptance criteria

- Structured-response/deadline failures have truthful fixed diagnostics and do
  not claim provider outage without a provider exception. — Implemented; CI passed
- The exact bound role policy compiles to only the trusted fixed grant; unrelated
  model-authored policy remains unchanged. — Implemented; CI passed
- Bound secret output and environment locations are canonical and have regression
  coverage. — Implemented; CI passed
- Required GitHub CI passes; no local test suite is run. — Passed run `47226027084` (7/7 checks).
- One fresh plan-only request is made only after exact-SHA deployment and clean
  read-only preflight. — Pending
- No customer plan decision, approval, apply, or destroy occurs. — Met

## Acceptance status

- Implementation and evidence are committed; full-head CI passed 7/7 checks in run `47226027084`. Awaiting PR merge and protected exact-SHA release.

## Tests / validation performed

- No local tests, per owner instruction. GitHub CI run `47226027084` passed all seven checks.
- Earlier candidate CI runs `47224317380` and `47225172055` exposed stale v93 expectations, synthetic diagnostic expectations, and required evidence headings; those are corrected.
- The v94 result and safe read-only diagnosis are recorded in `docs/test/test645.md`.

## Evidence files produced

- `docs/test/test645.md` records the v94 failure; append one post-release v94
  candidate result or the next assigned prompt version after CI/deployment.

## Boundaries

- Hosted calls are plan-only and limited to one fresh request after release.
- Never replay v94 or earlier failed run IDs.
- Do not approve/apply/destroy the synthetic customer workload.
- Do not read raw Nova output, saved-plan bytes, Terraform state, or signed URLs.

## Follow-up work

- Use the next single hosted result to identify the next candidate; do not release
  after each individual finding.
