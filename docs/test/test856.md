# test856 — chore: keep the empty v22 template key retained

Date: 2026-12-26

Execution type: local tests and GitHub CI

Customer repository: none (a control-plane change)

Commit: `dd56ad31c7ae8c6d22b83689c580c697ff085d93` (merge of `chore/retain-empty-v22-key` into `main`)

AWS account: none

AWS region: none

This report was written after the merge from PR #856's verification report; the PR is the primary record.

## Resources created

None. Tests and CI create no AWS resources.

## Commands executed

- `scripts/customer-aws-template-host.sh plan` with this change: `No changes. Your infrastructure matches the configuration.`

## Observed result

- Before: `has lifecycle.prevent_destroy set, but the plan calls for this resource to be destroyed`.

## Teardown

- Restores the empty v22 key to `retained_template_keys`, with a comment. Published template objects have `prevent_destroy`, so #855's removal made the template-host plan fail. No stack or setup link uses the key.
- Before: `has lifecycle.prevent_destroy set, but the plan calls for this resource to be destroyed`.

## Final boundary

- None.
