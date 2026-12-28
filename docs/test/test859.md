# test859 — fix(nova): let a plan granted no apply scope be planned again

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `8fba5a8d2f6a8407657c52dfea4bbae0e1d2a218` (merge of `fix/replan-blocked-scope` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #859's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3129 passed. `make lint` and `scripts/check_doc_conventions.py` are clean.

## Observed result

- Hosted attach plan 34932810: the runner manifest had `customer_apply_access.status: UNAVAILABLE`. A local replay of its saved plan raised "saved plan changes a resource outside its tenant prefix" because the distribution's comment had drifted. Replan returned 409 "this plan still applies".

## Teardown

No teardown recorded in the PR.

## Final boundary

- Hosted replan of that plan follows the deploy.
