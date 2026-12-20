# test613 — Nova conditional proposal contract

Date: 2026-12-01

Execution type: Source implementation and offline validation. No hosted Nova
request or customer infrastructure execution has been performed for this PR.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation scenario; source contents were
not retrieved for this package.

Commit: In progress, based on `0d191414ee51af69d98e4566511fd00034d8accb`.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

No cloud resources were created. No customer plan was approved, applied, or
destroyed.

## Commands executed

- Reviewed the bounded v67 validation categories and source contract; no raw
  model output was retrieved.
- Added a schema adapter for health assertion kinds with conditional fields.
- Added the typed `managed_rds_secret_consumers` input; trusted code compiles it
  to the fixed Lambda environment reference and RDS role-policy grant.
- Focused generator suite: `python -m pytest tests/test_terraform_generation.py -q` —
  119 passed.
- Full `make verify`: 2,230 tests passed, Ruff, Actions configuration, OpenAPI,
  and Compose syntax passed; one pre-existing Starlette/httpx deprecation warning.
- Documentation conventions and `git diff --check` passed.
- PR CI/review and hosted deployment remain pending.

## Observed result

The schema now isolates event-processing checks (with required source ID),
retrieval and inference checks (each with its own fixed fixture ID), and network
checks (with required port). All other health kinds stay in the shared array
under a restricted discriminator. A deterministic adapter translates these
fields into the established Pydantic contract, which remains authoritative.

The resource-argument schema now forbids model-authored secret references and
policy objects in those dynamic arguments. The typed binding schema names the
source RDS cluster, Lambda, role policy, and environment variable; trusted
normalization inserts only the fixed reference and grant before canonical ID
normalization rewrites every resulting graph reference consistently. Existing strict
contract and downstream policy checks still apply. The 7,347-byte Nova tool
schema uses only the supported root keys (`type`, `properties`, `required`) and
has no `$defs` or `$ref`. No security or policy validator was relaxed. Offline
validation does not prove that Nova will generate a valid proposal or that a
Terraform saved plan will be produced.

## Teardown

No resources were created, so no teardown is required.

## Final boundary

Preserve v67 run `ae3c5290-b28f-4412-95c9-60e8ec6401ba` as failed evidence. No
customer approval, apply, or destroy occurred. Do not inspect or record raw
model output.
