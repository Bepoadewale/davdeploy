# ticket614 — align Nova secret and health proposal schema

PR: #614
Branch: `fix/nova-health-secret-schema-614`

## Problem / goal

The deployed v68 hosted plan-only attempt failed before creating a saved-plan artifact. Safe diagnostics found that Nova still emitted secret references in unsupported resource argument locations and used `cleanup_required` with health kinds where the typed contract forbids it. This PR will remove contradictory generation/repair guidance, avoid asking Nova to author deterministic cleanup flags, and add regressions. It will not relax contract, provider, policy, or execution checks.

## Current repo state

- Base: `fc992f6bccac5a2635809894c26a2056e45f6907` (PR #613).
- PR #613 is merged. The exact release and v68 hosted failure are recorded in the private Nova ledger.
- No valid customer saved plan exists. Customer approval, apply, and destroy remain unperformed.

## Research / references used

- [Amazon Nova tool use](https://docs.aws.amazon.com/nova/latest/nova2-userguide/using-tools.html): use constrained schemas for tool input.
- Repository contract: `generated_deployment_contract.py` enforces typed assertion variants and top-level managed RDS secret-consumer bindings.

## Work planned for the PR

- Remove `cleanup_required` from Nova tool fields and instruct the model to omit it; deterministic typed defaults enforce required cleanup for the applicable assertion kinds.
- Replace stale secret-reference repair/generation guidance with one top-level `managed_rds_secret_consumers` binding example and explicitly prohibit nested model-authored references/grants.
- Add schema, normalization, and prompt consistency regressions.
- Preserve the v68 failure as evidence; only a newly deployed prompt may receive one fresh plan-only attempt.

## Acceptance criteria

- [ ] Tool schemas never expose `cleanup_required` as a model-authored field.
- [ ] Prompt and repair guidance consistently use the typed top-level managed secret binding.
- [ ] A positive binding example and omission rule are present.
- [ ] Existing strict contract and fixed policy behavior are unchanged.
- [ ] Focused and full verification, docs conventions, final-head CI, and review pass.
- [ ] After merge and exact control-plane deployment verification, at most one fresh v69 plan-only attempt is made; no customer approval, apply, or destroy occurs.

## Acceptance status

Implementation and validation are in progress.

## Tests / validation performed

- Baseline repository and v68 diagnostic reconciliation completed; no hosted request was made for this PR.
- Focused and full tests: pending.
- Documentation conventions and diff checks: pending.
- GitHub CI and review: pending.

## Evidence files produced

- `docs/test/test614.md`

## Boundaries

- Preserve the v68 failed run and its safe diagnostics as audit evidence.
- Do not retrieve raw model output or expose credentials, plan bytes, or Terraform state.
- Keep customer approval unset; do not apply or destroy a customer workload.
- Changes in this PR are limited to Nova generation guidance/schema tests and PR evidence. No AWS workload resources are to be created, modified, or destroyed.

## Follow-up work

After merge, verify exact deployed source/package identity before one fresh same-content review-only v69 attempt. If it does not produce an acceptable saved plan, preserve its diagnostics and address them offline before any subsequent hosted attempt.
