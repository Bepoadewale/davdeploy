# ticket767: gates 5 and 6 in the apply runner (health probes with a one-API broker session, teardown preparation and verification)

PR: https://github.com/Bepoadewale/davdeploy/pull/767
Branch: `feat/nova-health-and-teardown`

## Problem / goal

Hosted certification needs two more gates after a protected apply:

- **Gate 5:** the applied workload answers its declared health assertions.
- **Gate 6:** a destroy removes everything, and that is proven.

`terraform destroy` alone cannot remove a blueprint, because the DynamoDB table has deletion protection and the uploads bucket is versioned with `force_destroy = false`.

## Current repo state

- `main` after #766 (scope v7, profile v7).

## Research / references used

- Gate 4 runs (#751–#764) and the blueprint compiler's health assertions (`/health`, records, uploads, jobs).

## Work planned for the PR

- **Gate 5** (`nova_health_probes.py`): reads the single stage invoke URL from applied state and runs the plan's health assertions with SigV4. The outcome is `APPLIED_HEALTHY` or `APPLIED_UNHEALTHY` (a recorded outcome, never a hidden failure).
- **Probe credentials are a separate broker session bound to one API.** The runner asks `/api/v1/nova-apply/credentials` with `purpose=health` and the API ID. The broker derives the session from the approved apply scope: `execute-api:Invoke` on `…:<api_id>/*` only, plus `apigateway:GET` on that API only when it carries the tenant's `DavDeployProject` tag. Before issuing, the broker reads the API with those credentials and refuses any API that isn't the tenant's. The apply session itself gets no Invoke. The audit records the purpose, the API ID and both policy digests.
- **Gate 6** (`nova_teardown.py`): for a destroy-only plan, the runner first disables the table's deletion protection and empties the tenant bucket's versions, then runs the saved destroy plan and verifies that every recorded resource is gone. The tenant suffix is read from the approved session policy (list resources included), never from state.
- **Scope v8, profile v8:** adds `s3:DeleteObject`, `s3:DeleteObjectVersion` and `s3:ListBucketVersions` on the tenant bucket and its objects (`bucket*`), and `execute-api:Invoke` in the ceiling. Session at most 2,016 bytes. The template is re-rendered, and the previous key retained.

## Acceptance criteria

- [x] Tests:
  - the health session's exact statements and deterministic digest
  - refusal of any API ID other than one exact ID
  - the request model requires exactly one API for health
  - the broker refuses an untagged or wrong-tag API, and refuses health credentials for a non-blueprint scope before assuming any role
  - the teardown suffix is read from a real v8 policy
  - health and teardown outcome validation
- [ ] PR-head CI passes.
- [ ] Template `faa17f2a8a3cbcf123cb43cef1415a97fcf7d0e634f159cc17687c4550c91291` published, the stack updated, and the live role verified.
- [ ] Hosted gate 5 on an applied workload; gate 6 once a destroy-plan path exists.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,705 passed), `make lint`, `pyright` and `terraform-validate.sh`.

## Evidence files produced

- `docs/tickets/ticket767.md`

## Boundaries

- Probe credentials invoke only the one tenant API. Teardown actions act only on the tenant table and bucket named by the approved scope.

## Follow-up work

- A Nova destroy-plan path (`terraform plan -destroy` through the same review, preflight and approval), which gate 6 needs.
