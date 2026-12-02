# test636 — replay of hosted v87 outputs and local validation

Date: 2026-12-02 UTC
Execution type: Local replay of recorded v87 model outputs; no hosted run in this PR
Customer repository: `Bepoadewale/fitness-backend` (synthetic acceptance project; no customer workload executed)
Commit: `f5f722b7e6d52ca9c77dd912429fb2564494af35` (branch head)
AWS account: `654654474502` (pilot profile; used only for the local replay model call)
AWS region: `us-east-1`

## Resources created

None. The local replay created no AWS, Terraform, or CodeBuild resources. The replay called the Bedrock model through the pilot profile and wrote its raw output to a private scratch file outside the repository.

## Commands executed

- `.venv/bin/python -m pytest -q tests/test_terraform_generation.py` — 152 passed.
- `.venv/bin/python -m ruff check apps/api/src/davdeploy/terraform_generation.py tests/test_terraform_generation.py` — passed.
- Replay of the two recorded v87 outputs through the same normalizer chain and typed validation, before and after the change. Printed error paths, codes and issue names only.

## Observed result

- Before: both attempts were labelled as an unclassified extra `proposal` field.
- After: attempt 1 is labelled `secret_consumer_binding_not_compiled`; attempt 2 shows only three missing-rationale errors.

## Teardown

Not applicable. No resources were created.

## Final boundary

This PR does not approve, apply, or run any customer workload, and it does not establish a costed or policy-checked saved plan. The first hosted acceptance gate stays open until a hosted plan-only run produces one.
