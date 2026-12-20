# test612 — compact Nova proposal tool schema

Date: 2026-12-01

Execution type: Source investigation and offline implementation; hosted v67
verification is pending. This record does not authorize customer-plan approval
or apply.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation scenario; source contents were
not retrieved for this package.

Commit: In progress, based on `459ced8e832941d1652dfc9e5fb2cfb94206664d`.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

No cloud resources were created. No customer plan was approved or applied.

## Commands executed

- Read the v66 run's authenticated, bounded generation diagnostics only; no raw
  Nova proposal was retrieved.
- Measured the current tool schema from the local source contract.
- Reviewed official AWS Nova tool schema and constrained-output guidance.
- No new model request or AWS mutation was made.
- Added a Nova-specific compact proposal schema: 3,105 JSON bytes, root keys
  only `type`, `properties`, and `required`, with no `$defs` or `$ref`.
- The schema explicitly constrains `resource_type` to the existing 34-type
  plan-access allowlist and binds source revision, region, and context digest
  to trusted request values. The generic `arguments` object remains open and
  is still validated downstream.
- Focused verification passed: 227 tests across the gateway, generator,
  customer-review, and generated-run suites.

## Observed result

The v66 run returned a populated proposal, then failed deterministic validation
before artifact staging, CodeBuild, or Terraform. Safe diagnostics reported four
`resource_type` pattern mismatches, one invalid Lambda secret-reference
location, and missing `requirements`. The output schema passed to Nova is
11,467 bytes, seven levels deep, has 16 references, and carries root keys beyond
the documented basic ToolInputSchema fields. Its converter removes the
`resource_type` pattern. This is a confirmed schema/interface mismatch that
aligns with the failure; the raw response is unavailable, so the causal link to
each individual field error remains unproven.

The compact schema constrains required top-level fields, trusted context, and
allowed resource types. It also lists the exact RAG and inference fixture IDs;
the prompt maps each ID to its assertion kind. An automated review caught the
omission before merge, and the compact schema was corrected. Full
`GeneratedDeploymentProposal` and deterministic security/provider checks
remain authoritative after parsing. Full `make verify` passed again: 2,224
tests plus lint, configuration, OpenAPI, and Compose checks. Documentation
conventions passed. Corrected-head CI run `46537836588` passed all seven
checks, and automated review on `b0712d56` completed with no findings. Hosted
v67 verification remains pending. No valid saved plan is evidenced.

## Teardown

No resources were created, so no teardown is required.

## Final boundary

Preserve the v66 failed run `c4185a0a-1609-45a8-83c2-b8c665d0a9d1` and
submitted review `10dbb0dd-4c07-4c59-87ac-1b7484af5df8`. No customer plan was
approved, applied, or destroyed. Do not inspect or record raw Nova output.
