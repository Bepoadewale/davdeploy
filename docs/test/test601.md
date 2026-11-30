# test601 — IAM role name generation guidance

Date: 2026-11-30

Execution type: Hosted AWS plan-only generation failure followed by local
prompt/repair validation. No customer workload apply was attempted.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation input; source contents were
not retrieved.

Commit: pending on PR #601.

Deployed baseline: PR #600 merge
`266b2067672a7f5f3d42c949690b2531fdec509d`.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

The protected workflow applied only the exact control-plane saved plan for PR
#600. The hosted v58 Nova run created no customer resources or plan artifact.

## Commands executed

- Protected Terraform plan/apply workflows for the exact PR #600 merge SHA;
  the allowlisted summary was reviewed before apply.
- AWS read-only identity, API health, Lambda package hash, and exact release ZIP
  checksum verification.
- Authenticated read-only CLI/API reads for submitted-review state and safe
  v58 generation diagnostics. One new same-digest revision was created and
  submitted without a decision, followed by one v58 plan-only run.

## Observed result

## PR #600 deployment and v58 result

- PR #600 merged as `266b2067672a7f5f3d42c949690b2531fdec509d`. Final PR CI
  `46406663425`, final automated review, and merged-main CI `46407439477`
  passed.
- Protected plan `46408246975` was applyable/complete with 0 adds, 8 updates,
  0 destroys/replacements, one existing drift update, and eight unchanged
  outputs. IAM action/resource/condition scopes were unchanged; hosted
  certification remained disabled.
- Protected apply `46409451145` applied only that saved plan and completed
  database migrations. AWS account `654654474502` was verified and
  `/healthz` returned HTTP 200. All six Lambda package hashes were
  `00Ex9KIkXnSMs1qmZYta+k78+tU9yvzHbJ77o6n97dc=`; the exact versioned ZIP
  fetched for the merge SHA matched the deployed `davdeploy-api` CodeSha256.
- New revision `f5991b07-ffb4-4646-bdd8-c68cf25cd660` has the same source
  digest as prior review-only revisions and remains `SUBMITTED`,
  `decision=null`.
- Hosted v58 run `b35abd43-0302-40f3-ac0a-7c50d837dd9b` failed terminally
  before CodeBuild/Terraform with `NOVA_GENERATION_FAILED`, two attempts/one
  repair, 19,048 input tokens, 4,115 output tokens, 18,484 ms, and unknown
  estimated cost. Safe feedback: `plan_access_profile_mismatch`, category
  `unsafe_resource_scope`, resource `aws_iam_role`, field `name`. No raw model
  output was retrieved. No generated plan artifact or workload resource
  resulted. Preserve this run; do not retry it.

## PR #601 implementation and validation

The initial task and repair feedback now share the concrete accepted mapping:
literal role name `application-execution`, declared `name/resource_name`
output, and the typed reference on the dependent policy's `role` field.
Focused generation/review/run suites: 193 passed. Full `make verify`: 2,204
passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax
validation passed. Documentation conventions and `git diff --check` passed.

Record final CI/review, protected release evidence, and one v59 plan-only
result here. No customer workload is approved, applied, or certified.

PR #601 implementation head `6e3837f6d36a955bdb307364a8f90c10c398f80d`
passed all seven checks in run `46412575563`; automated review found no issues.
The final evidence head `56f54f514ef372eb54f7cc762315586fc68d7453` also passed
all seven checks in `46413515199`, including hosted `local-e2e` and
cloud-contract checks. Final automated review found no issues. Merge and
merged-main CI remain pending.

## Teardown

No customer resource or generated plan artifact was created, so no workload
teardown was needed.

## Final boundary

This evidence does not establish GPU readiness or customer lifecycle
certification.
