# test825 — fix: rebuild a static website plan's apply scope from trusted inputs

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `57abf1b62e1799b440e7b244f4ecc3adfee22fb3` (merge of `fix/static-site-trusted-apply-scope` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #825's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `pytest`: 2943 passed (new `test_a_static_site_scope_is_rebuilt_only_when_the_proposal_publishes_a_site`).
- `make lint` and `pyright`: pass.

## Observed result

```
deploy plan RECONCILIATION_REQUIRED PLAN_RESULT_RECONCILIATION_REQUIRED ... Failed check: Nova result manifest differs from verified run evidence.
```

## Teardown

No teardown recorded in the PR.

## Final boundary

The hosted re-plan runs after this deploys.
