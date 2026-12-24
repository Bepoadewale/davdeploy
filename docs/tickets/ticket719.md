# ticket719 — measure the Lambda environment as AWS does and drop default-valued variables

PR: https://github.com/Bepoadewale/davdeploy/pull/719
Branch: `fix/lambda-environment-json-size`

## Problem / goal

Protected apply run [51528463243](https://github.com/Bepoadewale/davdeploy/actions/runs/51528463243), from plan run 51528184995 on `fe95c9a`, failed on `davdeploy-api` and `davdeploy-worker`:

> Lambda was unable to configure your environment variables because the environment variables you have provided exceeded the 4KB limit. Measured size: 4098 bytes

Enabling hosted serverless certification for workspace `78c526ff-b7a4-460c-8f06-ae9078c7335f` adds `DAVDEPLOY_SERVERLESS_CERTIFICATION_WORKSPACE_IDS`. The PR #704 precondition (`<= 4000`) passed anyway, because it summed key and value lengths. AWS measures the JSON form, which adds about 5 bytes per variable; with 59 variables that is about 300 bytes. The other four functions in the plan updated; the API and worker kept their previous code and configuration.

## Current repo state

- `main` at `fe95c9a`.

## Research / references used

- The live `davdeploy-api` environment, read with the AWS CLI. Compact JSON of the live variables plus the allowlist variable comes to 4,098 bytes, matching AWS exactly.
- Code defaults: `DAVDEPLOY_AUTO_MIGRATE` "false" (`main.py`), `DAVDEPLOY_INTENT_SCHEMA_REPAIR_ATTEMPTS` "1" (`intent.py`), `DAVDEPLOY_DATABASE_NAME` "davdeploy" (`db.py`).

## Work planned for the PR

- `runtime_environment_size_bytes` becomes `length(jsonencode(local.runtime_environment))`. `jsonencode` also escapes `<` and `>`, so it slightly overstates the size.
- Drop `DAVDEPLOY_AUTO_MIGRATE`, whose value always equals the default. Set `DAVDEPLOY_DATABASE_NAME` and `DAVDEPLOY_INTENT_SCHEMA_REPAIR_ATTEMPTS` only when they differ from the defaults. The migration Lambda keeps its own database name.
- Result with certification enabled: 3,981 bytes as AWS measures it.

## Acceptance criteria

- [x] The precondition measures what AWS measures, with a regression test.
- [x] No runtime behavior changes: each dropped value equals the code default.
- [ ] PR-head CI passes.
- [ ] A protected plan and apply update `davdeploy-api` and `davdeploy-worker` with certification enabled.

## Acceptance status

- Met: verified locally. Pending: PR-head CI and the protected plan and apply.

## Tests / validation performed

- `.venv/bin/python -m pytest -q` — full suite passed. `bash scripts/terraform-validate.sh` and `terraform fmt -check` — passed. `make lint` — passed.

## Evidence files produced

- `docs/tickets/ticket719.md`

## Boundaries

No new permissions or feature switches.

## Follow-up work

- Run the canary and the protected plan and apply on the merged commit, and record the result.
