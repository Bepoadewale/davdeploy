# ticket717 — count Nova blueprint selection runs in the generation cost report

PR: https://github.com/Bepoadewale/davdeploy/pull/717
Branch: `fix/blueprint-runs-in-cost-report`

## Problem / goal

Since PR #678, hosted plans come from bounded blueprint selection (`nova-blueprint-selection-v1`), not free-form Terraform generation. The worker records that model usage, but `GET /api/v1/usage/model-generations` (PR #698) and the hosted run corpus (PR #699) only counted `terraform-nova2-contract-vN`. The first blueprint run would have been invisible to the success-rate and cost-per-plan report, and the corpus recorded only failures.

## Current repo state

- `main` at `80cf036`.

## Research / references used

- `service.py` records blueprint usage with `prompt_version=NOVA_BLUEPRINT_SELECTION_PROMPT_VERSION` on success and failure.
- Checked a reported Aurora gap at the same time: the Postgres blueprint already grants `secretsmanager:GetSecretValue` on its RDS-managed secret through the `database-secret-access` policy (`rds_managed_secret_access`, compiled in `generated_deployment_contract.py`). No change was needed.

## Work planned for the PR

- `model_generation_report`: count both prompt families; order Terraform versions, then blueprint versions, numerically.
- `nova_run_corpus.py`: extract either family, and record a run as succeeded when its evidence says "validated proposal" and states no failure.
- Tests and `nova-2-lite.md`.

## Acceptance criteria

- [x] Blueprint usage appears in the service report.
- [x] The corpus fixture is unchanged (34 runs) and the corpus can record a successful blueprint run.
- [ ] PR-head CI passes.

## Acceptance status

- Met: verified locally. Pending: PR-head CI.

## Tests / validation performed

- `.venv/bin/python -m pytest -q` — 2570 passed. `make lint`, `.venv/bin/pyright`, `python scripts/nova_run_corpus.py` — passed.

## Evidence files produced

- `docs/tickets/ticket717.md`

## Boundaries

Reporting only. No hosted run, AWS change or approval effect.

## Follow-up work

- Record the first hosted blueprint run with its full prompt version and outcome, then run `python scripts/nova_run_corpus.py --update`.
