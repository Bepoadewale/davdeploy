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

- [x] Tool schemas never expose `cleanup_required` as a model-authored field; typed assertion models still require true for the applicable kinds.
- [x] Prompt and repair guidance consistently use the typed top-level managed secret binding, including a concrete positive binding example.
- [x] A positive binding example and cleanup omission rule are present.
- [x] Existing strict contract and fixed policy behavior are unchanged.
- [x] Focused and full verification, docs conventions, and diff checks pass.
- [ ] Final-head CI and review pass.
- [ ] After merge and exact control-plane deployment verification, at most one fresh v69 plan-only attempt is made; no customer approval, apply, or destroy occurs.

## Acceptance status

Implementation commit: `18efeab44adc805fa94b8bd8652ee0320dbddc72`. Local validation is complete. GitHub CI and review remain pending.

## Tests / validation performed

- Baseline repository and v68 diagnostic reconciliation completed; no hosted request was made for this PR.
- Focused: `python -m pytest tests/test_terraform_generation.py -q` — 120 passed.
- Full: `GITHUB_PR_NUMBER=614 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,231 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed. One pre-existing Starlette/httpx deprecation warning remains.
- `GITHUB_PR_NUMBER=614 python3 scripts/check_doc_conventions.py` — passed.
- `git diff --check` — passed.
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
