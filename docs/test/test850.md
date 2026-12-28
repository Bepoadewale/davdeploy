# test850 — feat(nova): a static website's own domain, validated through public DNS

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `e2a94f0fdd42aecf30a1fb95bfe948c228840882` (merge of `feat/static-site-custom-domain` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #850's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- Local replays of the full plan pipeline, both phases (request, attach): review findings only, pricing COMPLETE (0–898), apply scope `nova-apply-plan-scope.v16` READY.
- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 3103 passed.
- `make lint PY=.venv/bin/python`: exit 0. `.venv/bin/pyright`: 0 errors. `make openapi-check`: exit 0. `scripts/terraform-validate.sh`: exit 0.

## Observed result

- Replay request: `APPLY nova-apply-plan-scope.v16`, `PRICING COMPLETE 0 898 []`.
- Replay attach: `APPLY nova-apply-plan-scope.v16`, `PRICING COMPLETE 0 898 []`.

## Teardown

- The hosted cycle with `calc.davdeploy.tech` (request, add records, attach, serve, teardown) runs after merge and the template publish.

## Final boundary

- The hosted cycle with `calc.davdeploy.tech` (request, add records, attach, serve, teardown) runs after merge and the template publish.
- The frontend panel follows in the frontend repo.
