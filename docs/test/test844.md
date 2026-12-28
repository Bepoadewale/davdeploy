# test844 — chore: retain the v18 apply role template key

Date: 2026-12-26

Execution type: local tests and GitHub CI

Customer repository: none (a control-plane change)

Commit: `54e477edb375e0dde22f7d6f6e57b48ef055683b` (merge of `chore/retain-apply-template-v18` into `main`)

AWS account: none

AWS region: none

This report was written after the merge from PR #844's verification report; the PR is the primary record.

## Resources created

None. Tests and CI create no AWS resources.

## Commands executed

- `pytest -q`: 3065 passed.
- `terraform-validate`: passed.

## Observed result

None.

## Teardown

- The template-host plan (expected: 1 or 2 to add, 0 to change, 0 to destroy) runs at publish.

## Final boundary

- The template-host plan (expected: 1 or 2 to add, 0 to change, 0 to destroy) runs at publish.
