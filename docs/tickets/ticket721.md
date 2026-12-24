# ticket721 — Nova apply policy measurement for the DynamoDB blueprint

PR: https://github.com/Bepoadewale/davdeploy/pull/721
Branch: `docs/nova-apply-blueprint-policy-measurement`

## Problem / goal

Before extending the apply permissions to the DynamoDB blueprint, measure whether the exact-ARN session policy can carry it.

## Current repo state

- `main` at `db68e6e`.

## Research / references used

- `nova_apply_access.py`, `nova_blueprints.compile_blueprint`, `generated_deployment_contract.terraform_resource_blocks`.

## Work planned for the PR

- ADR-015 (Proposed), with the measurement, the options and the IAM boundary constraint.

## Acceptance criteria

- [x] Measurement recorded with its method.
- [ ] PR-head CI passes.

## Acceptance status

- Met: documentation only. Pending: PR-head CI.

## Tests / validation performed

- `check_doc_conventions.py` passed.
- The measurement ran `build_nova_apply_access_policy` locally on 15 of the 19 compiled resources, with temporary profiles: 5,231 bytes, against a 2,048-byte limit.

## Evidence files produced

- `docs/decisions/ADR-015-nova-blueprint-apply-access.md`

## Boundaries

No code or AWS change.

## Follow-up work

- Implement the chosen option once the owner decides.
