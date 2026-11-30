# test598 — API Gateway integration target reference

Date: 2026-11-30

Execution type: Real hosted AWS plan-only generation failure followed by local
validation. No customer workload apply was attempted.

Repository: `Bepoadewale/davdeploy`

Commit: implementation pending on draft PR #598.

Customer repository: Synthetic Nova validation repository; source contents
were not retrieved.

Deployed baseline: PR #597 merge
`8ff05ff7f47fbd1f52e4ba7d14ed51f2058e59e3`.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

None by the hosted v55 plan-only run. The control-plane release changed only
the previously reviewed control-plane Lambda packages and scoped artifact
references. No customer workload resource was created.

## Commands executed

- Protected workflow: verify the exact PR #597 merge-SHA plan/apply and exact
  AWS release package identity; verify DB migration result and `/healthz`.
- AWS read-only CLI: verify account identity, six control-plane Lambda hashes,
  local Terraform monitor, and hosted Terraform-run concurrency.
- Authenticated DavDeploy CLI: verify administrator role, same-account
  connection setup, source-plan approval-required state, and prior run
  history; create and submit one same-digest unapproved review revision and
  queue one hosted v55 plan-only run.
- Authenticated read-only CLI: retrieve only allowlisted validation
  diagnostics. No raw proposal, saved plan, Terraform state, credentials, or
  signed artifact reference was retrieved.

## Observed result

### PR #597 release and v55 baseline

- Protected apply `46385245738` succeeded for exact merge SHA
  `8ff05ff7f47fbd1f52e4ba7d14ed51f2058e59e3`; the saved plan was verified and
  applied, and the DB migration step completed.
- AWS caller was account `654654474502`. `/healthz` returned HTTP 200. All six
  Lambda package hashes matched the versioned exact-commit artifact:
  `AhNQErJiV2vEKsQqURrPdsJ0hBfDq0v+P5BvUd9bYDs=`.
- Source plan `17caa57d-a5f1-4ab9-9f30-9eb1179789cb` remains
  `APPROVAL_REQUIRED`, with no decision. Fresh same-digest review revision
  `aa377e9c-8a07-4e73-9513-f21aa32c37f2` remains `SUBMITTED`,
  `decision=null`, `UNEXECUTED_APPROVAL_ONLY`.
- v55 run `eee6a802-2383-49f5-be4e-e27fa40ef409` failed before CodeBuild or
  Terraform with `NOVA_GENERATION_FAILED` / `proposal_invalid`, prompt v55,
  two attempts/one repair, 18,435 input tokens, 4,395 output tokens, 19,049
  ms; estimated cost unavailable. Sanitized issue `unknown_reference_output`
  identifies target category `api`, consumer category `api`, target type
  `aws_apigatewayv2_integration`, consumer type `aws_apigatewayv2_route`, and
  reference type `resource_name`. No artifact, plan, or workload resources
  resulted.

### PR #598 implementation and validation

- Focused API Gateway normalization/compiler/generation/policy/run suites:
  261 passed. Full `make verify`: 2,192 passed; Ruff, Actions configuration,
  OpenAPI snapshot, and Compose syntax checks passed. Documentation conventions
  and `git diff --check` passed.
- PR #598 implementation commit, CI/review, protected exact-SHA deployment,
  and post-deployment hosted v56 plan-only run completed. Commit
  `bf181b5c4d5b917208b361d104c7ef99c3489037` passed all seven checks in GitHub
  Actions run `46389138003`; automated code review completed with no findings.
  The required evidence commit passed all seven checks in run `46389910441`;
  PR #598 merged as `f856e1f8e7869cd78a968ca7bf410e7f1d9a5251`. Protected
  plan `46391404202` and exact saved-plan apply `46392526412` succeeded; the
  `terraform-apply` environment review was approved under standing
  authorization, and migration verification succeeded. `/healthz` returned
  HTTP 200. All six Lambda hashes matched the exact versioned S3 release ZIP
  (`9490q2fU99072vwM1iy++6iVOE8ywTgGPi9T5kmPo9c=`).
- Fresh unapproved review revision `90d1e301-d584-478e-8275-641b19a72d09`
  preserves source-plan content digest
  `fd5fe3df754750cbb62ab06c4d41c125d0aa3c12bb7304917f5ed3905f272d14`; its
  state is `SUBMITTED`, `decision=null`, `UNEXECUTED_APPROVAL_ONLY`.
- v56 plan-only run `2d5d0e48-8cb7-47ef-9b90-75ee15541cf9` failed before
  CodeBuild/Terraform with `NOVA_GENERATION_FAILED` / `proposal_invalid`, two
  attempts/one repair, 18,673 input tokens, 4,673 output tokens, 29,344 ms;
  estimated cost unavailable. Sanitized feedback: `plan_access_profile_mismatch`,
  `unsafe_resource_scope`, `aws_iam_role.arguments.name`. No raw proposal was
  retrieved; no artifact or customer resources resulted. PR #599 addresses the
  next bounded prompt repair; see `test599.md`.
- No customer plan was approved or applied. This release and run do not prove
  a valid composed plan, customer deployment, GPU readiness, or lifecycle
  certification.

## Teardown

The v55 run created no workload resources or plan artifact; no workload
teardown was needed. Keep its failed run and submitted unapproved revision as
audit evidence.

## Final boundary

No customer plan was approved or applied. This evidence is not proof of a
valid composed plan, customer deployment, GPU readiness, or lifecycle
certification.
