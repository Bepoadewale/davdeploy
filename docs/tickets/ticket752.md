# ticket752: retain the previous Nova apply-role template before publishing role profile v4

PR: https://github.com/Bepoadewale/davdeploy/pull/752
Branch: `chore/retain-nova-apply-template-v3`

## Problem / goal

#751 changed the customer Nova apply-role template (role profile v4). The template host plan refused, `Instance cannot be destroyed`, because the previous immutable key `customer-nova-apply-role-dc3a3956….yaml` is `prevent_destroy` and wasn't yet in `retained_template_keys`. The variable says to append the formerly current key before publishing a later revision.

## Current repo state

- `main` at `291a375` (after #751). The new template's sha256 is `3800f4f91f974c219792d2e7b3ed89058dce71d08a2c735cccf0ee638505c2af`.

## Research / references used

- `connection-template-host/variables.tf` `retained_template_keys`.
- The template host plan output.

## Work planned for the PR

- Append the previous Nova apply-role key to `retained_template_keys`, so existing stacks and setup links keep working.

## Acceptance criteria

- [x] `terraform-validate.sh` and the connection contract tests pass.
- [ ] PR-head CI passes.
- [ ] The template host plan publishes the new key without destroying the old one.

## Acceptance status

- Met locally.

## Tests / validation performed

- `scripts/terraform-validate.sh`.
- `pytest tests/test_customer_aws_connection_contract.py`.

## Evidence files produced

- `docs/tickets/ticket752.md`

## Boundaries

- Configuration only.

## Follow-up work

- Point `NOVA_APPLY_ROLE_TEMPLATE_URL` at the new key and update the customer stack.
