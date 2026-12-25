# ticket789: retain the role profile v8 Nova apply-role template before publishing profile v9

PR: https://github.com/Bepoadewale/davdeploy/pull/789
Branch: `chore/retain-nova-apply-template-v8`

## Problem / goal

#788 changed the customer Nova apply-role template (role profile v9). The previous immutable key is `prevent_destroy`, so it must be in `retained_template_keys` before the template host publishes the new key.

## Current repo state

`main` at `9015519` (PR #788).

## Research / references used

`connection-template-host/variables.tf` and the procedure in ticket752.

## Work planned for the PR

- Append `customer-nova-apply-role-faa17f2a8a3c….yaml`, the key the current setup links use, to `retained_template_keys`.

## Acceptance criteria

- [x] Terraform validates and the connection-contract tests pass.
- [ ] The template host plan adds only the v9 key.

## Acceptance status

Repository change complete. The template host plan and apply follow the merge.

## Tests / validation performed

- `scripts/terraform-validate.sh` passes.
- `tests/test_customer_aws_connection_contract.py`: 11 passed.

## Evidence files produced

None.

## Boundaries

One retained key. No other template changes.

## Follow-up work

Publish the v9 key, point `NOVA_APPLY_ROLE_TEMPLATE_URL` at it, and update the customer stack.
