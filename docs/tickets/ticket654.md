# ticket654 — combine RDS credential and rationale repair feedback

PR: https://github.com/Bepoadewale/davdeploy/pull/654
Branch: `fix/nova-v103-rds-guidance-654`

## Problem / goal

The single v102 hosted run failed after five attempts with a literal RDS
`master_password` argument and two missing resource rationales. The contract
already emits separate safe feedback for each; the bounded result shows Nova
did not repair all three together. Combine these related instructions so one
repair attempt can fix the complete proposal while preserving strict
credentials, binding, provider-schema, and plan-only boundaries.

## Current repo state

- Backend `main` is `5710cc7ca74ec6f8121606bf7541be14fafbcdd4` after PR #653
  merged and merged-main CI passed all seven checks.
- v102 protected plan/apply succeeded; all six Lambda packages and health were
  verified. Fresh preflight passed, and exactly one v102 hosted request ran.
- Hosted run `81a662dd-f5cb-4bd5-a032-8ea3375b6747` failed
  `proposal_invalid` after 5 attempts / 4 retries. Safe feedback reported an
  RDS password argument and two missing `resources[*].rationale` values. No
  artifact, proposal hash, or customer mutation resulted.
- Complete v101/v102 release, preflight, and hosted evidence is recorded in
  `docs/test/test653.md`.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py` sanitizes credential and
  rationale failures, builds combined repair guidance, and removes a literal
  RDS cluster password only when managed master credentials are enabled.
- `_normalize_nova_managed_rds_secret_consumers` compiles an explicitly
  selected RDS/Lambda/inline-policy binding and enables the RDS-managed
  password. The provider schema and plan policy remain authoritative.
- `docs/DEVELOPMENT_WORKFLOW.md` records the project-wide batching, read-only
  preflight, and single-watcher practices.

## Work planned for the PR

- Add fixed combined guidance for an RDS cluster password diagnostic paired
  with missing resource rationales. Direct Nova to remove literal passwords,
  use the managed-secret path when a Lambda consumes the value, preserve
  explicit opt-outs, and complete every rationale in the same full proposal.
- Apply that guidance only to the exact safe diagnostic combination; retain
  separate guidance for unrelated credential fields.
- Advance the generation prompt contract to v103 and add regression coverage
  for combined guidance and nonmatching failures.
- Keep all strict typed references, secret checks, initialized provider
  schema, plan policy, and review-only boundary in place. Do not run local
  tests.

## Acceptance criteria

- The exact RDS password plus rationale combination receives one coherent,
  value-free repair instruction on a single retry.
- Unrelated credential diagnostics retain their current fixed guidance.
- Literal passwords remain rejected unless the explicit managed-secret
  normalizer removes them; explicit managed-password opt-out remains fail-closed.
- Required PR checks pass on final head and merged `main`.
- After exact-SHA protected release and fresh clean preflight, at most one v103
  hosted plan-only request is made; its artifact or terminal failure is
  recorded.
- No customer decision, approval, apply, destroy, or workload mutation occurs.

## Acceptance status

- [x] Combined guidance and regression coverage are implemented; final CI is
      pending.
- [ ] Final-head and merged-main CI pass.
- [ ] Protected release and one fresh hosted acceptance request complete.
- [x] The v102 failure is recorded, terminal, and will not be replayed.

## Tests / validation performed

- No local test suite will be run under the active Nova owner preference.
- Required GitHub Actions and one hosted plan-only acceptance request are the
  validation gates.
- `git diff --check` may be used for whitespace only; it is not a test.

## Evidence files produced

- `docs/test/test653.md` — prior v101/v102 hosted evidence.
- `docs/test/test654.md` — v103 hosted evidence to be completed.

## Boundaries

- Never replay a terminal hosted run.
- Do not inspect or persist raw model output, customer payloads, credentials,
  signed URLs, saved-plan bytes, or Terraform state.
- Stop at the customer decision boundary if a valid review-only artifact is
  produced.

## Follow-up work

- v103 reached terminal `proposal_invalid`; details are recorded in
  `docs/test/test654.md`. PR #656 batches the exact typed role-ARN repair.
- Batch any new safe findings from CI or the one hosted request before a later
  candidate release. Keep known failure modes in the PR ticket and per-run
  evidence so later agents can trace and resolve them quickly.
