# test871 — fix(nova): a failed plan can be planned again

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `6797eb19f0a8bb0788dd47235693b7d4f6471763` (merge of `fix/retry-failed-plan` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #871's verification report; the PR is the primary record.

## Resources created

- Hosted POST destroy at 17:41 returned run 25e3daed (created 17:39, FAILED). Replan returned `409 only a ready plan, or one whose result was refused, can be planned again`.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3183 passed. `make lint` is clean.

## Observed result

- Hosted POST destroy at 17:41 returned run 25e3daed (created 17:39, FAILED). Replan returned `409 only a ready plan, or one whose result was refused, can be planned again`.

## Teardown

- A hosted VM teardown plan failed on a plan-role read (fixed in #870) and then could not be retried.
- A new teardown request matched the failed run's request digest and returned that failed run. Replan refused anything but ready or refused plans. The customer had no way to tear the deployment down.
- [ ] Hosted VM teardown
- Hosted POST destroy at 17:41 returned run 25e3daed (created 17:39, FAILED). Replan returned `409 only a ready plan, or one whose result was refused, can be planned again`.
- The hosted teardown follows this deploy.

## Final boundary

- The hosted teardown follows this deploy.
