# test634 — hosted v87 replay and v88 classifier fix

Date: 2026-12-02 UTC
Execution type: local replay of recorded v87 model outputs, then one hosted plan-only request after deployment
Commit: pending protected plan/apply for merge SHA
AWS account: `654654474502` (pilot profile, read-only checks)
AWS region: `us-east-1`

## Local checks (before hosted)

- `tests/test_terraform_generation.py`: 152 passed, including two new tests:
  `test_nova_single_object_lambda_environment_is_compiled_as_one_block` and
  `test_unconsumed_secret_consumer_binding_gets_its_own_safe_issue`.
- `ruff check` passed on the changed source and test files.
- Replay of the two recorded v87 outputs: see `docs/tickets/ticket634.md` for the before and after table.

## Hosted result

Pending. Recorded after merge, protected plan and apply, and one fresh plan-only request.
