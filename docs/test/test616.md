# test616 — Nova tool-schema closure and resource label constraints

Date: 2026-12-01

Execution type: Hosted Nova plan-only validation plus source implementation; no customer infrastructure execution.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation scenario; customer source contents were not retrieved.

Commit: `1d8af86ca87ed6ef84caf577ea36d20396d3339b` (initial implementation commit; subsequent evidence updates are tracked in PR #616).

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

No AWS workload resources were created. The run failed during Nova proposal validation before CodeBuild or Terraform. No customer plan was approved, applied, or destroyed.

## Commands executed

- Reconciled PR #615 as merged to `64c221d1f9a52880611b1d973d9c42e2994a2980`; protected control-plane apply run `46568420404` succeeded for that exact commit.
- Queried the hosted run through the authenticated API using only safe status and sanitized diagnostics; no raw model response, plan, state, or token was retrieved.
- Reused the existing same-content revision `6cd1def6-a654-418a-b68e-22fc3c3a9891`; confirmed `SUBMITTED`, `decision=null`, and `UNEXECUTED_APPROVAL_ONLY` before one explicit retry.
- v70 run `e19340d2-0a8d-4239-90e0-a1094dc4e886` reached `FAILED` with no artifact and no CodeBuild.
- Focused tests: 208 passed. Full `make verify`: 2,235 passed; lint, Actions configuration, OpenAPI snapshot, Compose syntax, docs conventions, and diff checks passed. Required PR CI and automated review remain pending.

## Observed result

The v70 run failed as `proposal_invalid` after two attempts and one repair. Sanitized feedback reported nine `string_pattern_mismatch` entries at `resources[*].name` and `extra_forbidden` at `proposal`. This points to a missing `name` pattern and an open root tool schema. Input/output token counts were 24,114/5,116; measured cost was unavailable. No saved plan exists.

## Teardown

No workload resources were created, so no teardown is required. The existing unrelated Batch definitions and lineage evidence were not changed.

## Final boundary

The same-content revision remains unapproved and unexecuted. No customer workload was approved, applied, destroyed, or certified. Preserve the failed run as audit evidence.
