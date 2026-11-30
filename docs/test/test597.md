# test597 — Safe Lambda HTTP health target repair

Date: 2026-11-30

Execution type: Hosted AWS plan-only generation failure followed by local
validation. No customer workload apply was requested.

Repository: `Bepoadewale/davdeploy`

Commit: corrected source
`dcb34e1093ca1d04a16e0a868603f8f6275971d6` on PR #597 (initial implementation
`fceaac2b4ee49f055011ceda128addc961aaf2e2`).

Customer repository: Synthetic Nova validation repository; source contents
were not retrieved.

Deployed baseline: PR #596 merge
`0b196e570ff2909f9aa8a78c4c2657219542db0f`.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

None. The v54 request failed before CodeBuild/Terraform; the control-plane
release itself changed only the previously reviewed control-plane Lambda
packages and release artifact.

## Commands executed

- Authenticated CLI: verify the existing administrator session, create and
  submit one fresh unapproved review-only revision with the established
  digest, and request exactly one hosted v54 plan-only run.
- Authenticated read-only CLI: inspect only sanitized generation diagnostics.
  No raw proposal, plan, state, credentials, or signed artifact reference was
  retrieved.
- Protected workflow: inspect the completed exact-SHA saved-plan apply and
  verify the AWS caller, API health, and release package identity.
- AWS read-only CLI: verify local Terraform monitor and hosted Terraform run
  status before queueing the plan-only request.

## Observed result

### Hosted v54 baseline

- Source plan `17caa57d-a5f1-4ab9-9f30-9eb1179789cb` remains
  `APPROVAL_REQUIRED` with no decision.
- Fresh review revision `63ec3ba2-8602-448f-b6e9-2f77acba58b9` has digest
  `fd5fe3df754750cbb62ab06c4d41c125d0aa3c12bb7304917f5ed3905f272d14`, is
  `SUBMITTED`, has `decision=null`, and is `UNEXECUTED_APPROVAL_ONLY`.
- Hosted run `beafa610-b936-4b41-a04d-3819e2653659` reached terminal state
  `FAILED` / `NOVA_GENERATION_FAILED` before CodeBuild. Prompt v54 made two
  attempts and one bounded repair: 18,437 input tokens, 2,938 output tokens,
  13,996 ms; estimated cost unavailable.
- Sanitized feedback: `proposal_invalid`, `value_error`, field
  `health_assertions[*].target_resource_id`, issue
  `incompatible_health_target`, assertion `http_response`, observed type
  `aws_lambda_function`. Fixed guidance says to target the declared API
  Gateway stage only when its declared API, route, integration and Lambda are
  connected. No proposal values were retrieved.
- No CodeBuild build, Terraform plan, artifact, approval, apply, destroy, or
  workload resources resulted from the run.

### Control-plane release verification

- Protected exact-SHA saved-plan apply run `46375137195` succeeded for PR #596
  merge SHA `0b196e570ff2909f9aa8a78c4c2657219542db0f`.
- Caller identity was AWS account `654654474502`.
- `https://api.davdeploy.tech/healthz` returned HTTP 200.
- All six control-plane Lambda package hashes matched the exact versioned
  release artifact for the merge SHA.
- Local Terraform monitor contained 75 records and zero active operations;
  no hosted Terraform plan/apply workflow was active before the plan-only
  request.

### PR #597 implementation and validation

- Focused suites: 200 passed (generation, customer review, plan runs, and the
  graph normalizer); one existing Starlette/httpx deprecation warning.
- Full `make verify`: 2,181 tests passed; Ruff, Actions configuration, OpenAPI
  snapshot, and Compose configuration checks passed. Compose syntax only; no
  local stack was started.
- Documentation convention checks and `git diff --check` passed.
- Earlier PR CI runs `46379512861` and `46380212864` passed all seven checks.
  Review identified API Gateway `ANY` route precedence; the correction now
  accepts only an exact method/path route and adds a precedence regression
  test. Corrected-head CI run `46381559774` passed all seven checks. Follow-up
  review of the corrected source found no major issues, and its comment thread
  is resolved. Exact protected deployment and one fresh hosted v55 plan-only
  result remain pending.
- No raw proposal, saved-plan values, state, credentials, or signed artifact
  references were retrieved.

### Post-merge deployment and v55 follow-up (recorded by PR #598)

- PR #597 merged as `8ff05ff7f47fbd1f52e4ba7d14ed51f2058e59e3`; merged-main CI
  run `46383372702` passed all seven checks. Protected exact-SHA plan
  `46384104769` and apply `46385245738` succeeded. The apply verified the
  saved plan and completed database migrations.
- Caller identity was AWS account `654654474502`; `/healthz` returned HTTP
  200; all six Lambda package hashes matched the exact merged-SHA artifact
  (`AhNQErJiV2vEKsQqURrPdsJ0hBfDq0v+P5BvUd9bYDs=`).
- Fresh same-digest revision `aa377e9c-8a07-4e73-9513-f21aa32c37f2` remains
  submitted, unapproved, and `UNEXECUTED_APPROVAL_ONLY`. v55 run
  `eee6a802-2383-49f5-be4e-e27fa40ef409` failed before CodeBuild/Terraform
  with safe `unknown_reference_output` feedback for a typed API Gateway
  route-to-integration reference. No artifact or customer resources resulted.
- No customer plan was approved/applied and no workload or GPU capability is
  claimed as deployed or certified. Full safe diagnostics are in
  `docs/test/test598.md`.

## Teardown

No workload resources or plan artifact were created; no workload teardown was
needed. The synthetic review revision and failed run remain as audit evidence.

## Final boundary

The v54 request did not produce a Terraform plan or customer resources. No
customer plan is approved or applied, and no customer workload or GPU
deployment is claimed as live or certified.
