# test866 — fix(nova): accept a refreshed VM launch template's unset IPv6 metadata

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `948921926bee27c13c64ef3057ed6136b2b95edb` (merge of `fix/vm-refreshed-template` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #866's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3165 passed. `make lint` is clean.
- State replay: only the `ecr_force_delete_pilot_review`, `vm_origin_http_review` and `vm_public_address_review` findings remain. `PRICING COMPLETE 1268 2411`.

## Observed result

- Hosted: `Nova plan runner failed closed; failure_code=PLAN_POLICY_DENIED`. In the replay before the fix, the template's `metadata_options` held `"http_protocol_ipv6": ""`.

## Teardown

- State replay: only the `ecr_force_delete_pilot_review`, `vm_origin_http_review` and `vm_public_address_review` findings remain. `PRICING COMPLETE 1268 2411`.

## Final boundary

- The hosted re-apply follows this deploy.
