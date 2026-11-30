# ticket598 — Bind API Gateway routes to declared integrations

PR: #598
Branch: `fix/nova-apigateway-integration-target-598`

## Problem / goal

After PR #597 deployed the exact API Gateway stage health-target correction,
the fresh hosted v55 request advanced past that issue and failed on a typed
reference from `aws_apigatewayv2_route.target` to
`aws_apigatewayv2_integration`. Safe feedback says the target declares no
outputs. Repair only this exact provider-backed edge: the integration's
computed `id`, represented as `resource_name`, and Terraform's fixed
`integrations/` target prefix. Do not allow arbitrary expressions or literal
generated references.

## Current repo state

- Backend main and control plane are PR #597 merge
  `8ff05ff7f47fbd1f52e4ba7d14ed51f2058e59e3`; protected apply run
  `46385245738` succeeded and migrations completed. `/healthz` returned HTTP
  200; all six Lambda package hashes match the exact merged-SHA artifact in
  account `654654474502`, region `us-east-1`.
- Hosted same-digest review revision `aa377e9c-8a07-4e73-9513-f21aa32c37f2`
  for source plan `17caa57d-a5f1-4ab9-9f30-9eb1179789cb` is `SUBMITTED`,
  `decision=null`, and `UNEXECUTED_APPROVAL_ONLY`.
- Hosted v55 run `eee6a802-2383-49f5-be4e-e27fa40ef409` failed before
  CodeBuild/Terraform with `NOVA_GENERATION_FAILED` / `proposal_invalid`, two
  attempts and one repair; 18,435 input tokens, 4,395 output tokens, 19,049
  ms; estimated cost unavailable. Safe categories identify API integration
  target, API route consumer, `resource_name` reference, and missing outputs.
  No raw proposal was retrieved; no artifact, build, plan, or customer
  resources were produced.
- The source architecture still does not establish private storage, relational
  write/read, asynchronous work, or live regional pricing. No customer plan
  approval, workload apply, or GPU certification occurred.

## Research / references used

- Existing `normalize_api_gateway_id_reference` repairs only a known API
  Gateway v2 field/reference pair when the provider exposes computed `id`.
- The locked AWS provider schema validates declared output paths and reference
  types before the plan runner. The `aws_apigatewayv2_integration` resource
  exposes computed `id` as its integration identifier.
- The AWS provider documents route `target` as `integrations/<integration_id>`.
  Emit that fixed prefix only for an exact typed route target reference to a
  declared `aws_apigatewayv2_integration`; do not compile arbitrary model
  expressions.
- References: [AWS provider: `aws_apigatewayv2_integration`](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/apigatewayv2_integration), [AWS provider: `aws_apigatewayv2_route`](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/apigatewayv2_route).

## Work planned for the PR

- Normalize only `aws_apigatewayv2_route.arguments.target` typed references
  whose target is a declared API Gateway v2 integration and whose output is
  absent or not the known computed `id`.
- Add the exact declared `id/resource_name` provider output only when no
  conflicting or malformed output declaration exists; rewrite that exact
  reference to `id/resource_name`.
- Compile that exact typed field to
  `integrations/${aws_apigatewayv2_integration.<name>.id}`. Other fields,
  resource types, literals, expressions, and reference forms retain existing
  validation behavior.
- Add generation, normalizer, compiler, malformed/ambiguous, and fail-closed
  tests. Bump prompt telemetry to v56 and preserve bounded Nova repair.
- After merge and exact release verification, run one new unapproved hosted
  v56 plan-only request. No customer approval/apply/destroy.

## Acceptance criteria

- [ ] Only a typed route target to a declared API Gateway v2 integration can
      be normalized to provider-computed `id/resource_name`.
- [ ] Provider output conflicts, malformed or duplicate resource identities,
      non-route consumers, wrong resource types, and non-reference values fail
      closed without rewriting.
- [ ] The compiler emits only the fixed `integrations/` prefix plus the exact
      trusted resource reference for the supported field.
- [ ] Other resources/arguments, customer requirements, authorization, policy,
      and execution boundaries remain unchanged.
- [ ] Focused tests, full verification, docs conventions, and diff checks pass.
- [ ] Required CI and review pass; the exact merged-SHA protected release and
      live artifact identity are verified.
- [ ] One fresh hosted v56 plan-only result is recorded with no decision,
      apply, destroy, or customer workload claim.

## Acceptance status

- [x] Hosted v55 failure reconciled with safe diagnostics; no proposal values
      were retrieved and no workload resources were created.
- [x] Implementation and local verification: 261 focused tests, full
      `make verify` (2,192 tests, Ruff, Actions configuration, OpenAPI, Compose
      syntax), documentation conventions, and `git diff --check` pass.
- [x] PR #598 final implementation commit `bf181b5c` passed all seven checks
      in run `46389138003`; automated code review completed with no findings.
- [x] Protected release verification.
- [x] Hosted v56 plan-only result recorded with no customer decision, apply,
      destroy, or workload claim; a separate safe policy-profile failure led to
      PR #599.

## Tests / validation performed

- Focused tests: 261 passed. Full `make verify`: 2,192 passed, Ruff passed,
  Actions configuration passed, OpenAPI snapshot matched, and Compose
  configuration parsed. Documentation conventions and diff checks passed.
- GitHub Actions CI/review passed for `bf181b5c`; run `46389138003`, all
  seven checks. Automated review completed with no findings. The required
  evidence update passed all seven checks in run `46389910441`; PR #598 merged
  as `f856e1f8e7869cd78a968ca7bf410e7f1d9a5251`. Protected plan
  `46391404202` and exact saved-plan apply `46392526412` succeeded; the
  `terraform-apply` environment review was approved under standing
  authorization. Migration verification succeeded, `/healthz` returned HTTP
  200, and all six control-plane Lambda hashes matched the exact merged-SHA
  release ZIP (`9490q2fU99072vwM1iy++6iVOE8ywTgGPi9T5kmPo9c=`).
- Hosted v56 plan-only run `2d5d0e48-8cb7-47ef-9b90-75ee15541cf9` failed
  before CodeBuild/Terraform after two attempts/one semantic repair (18,673
  input tokens, 4,673 output tokens, 29,344 ms; estimated cost unavailable).
  Sanitized feedback is `plan_access_profile_mismatch`, category
  `unsafe_resource_scope`, resource `aws_iam_role`, field `name`. No raw
  proposal was retrieved; no artifact, plan, apply, or workload resources
  resulted. The revision remains submitted with no decision. PR #599 records
  the next bounded prompt repair.

## Evidence files produced

- `docs/test/test598.md` records the v55 failure baseline and will record the
  PR's implementation/release result.
- `docs/test/test597.md` and `docs/tickets/ticket597.md` are updated with
  PR #597's final deployment and v55 hosted result without removing prior
  evidence.

## Boundaries

- No local Compose stack. No customer approval, apply, or destroy. No control
  plane mutation outside the protected exact-saved-plan workflow.
- Preserve run/revision audit evidence, root checkout's protected artifacts,
  and unrelated draft PR #519.
- Do not infer that a generated plan is costed or valid for customer execution.

## Follow-up work

- Use the next hosted run's sanitized first failure to choose the next bounded
  dependency-ready repair. A saved plan must still prove the composed API +
  private storage + database + async requirements, live price evidence, and
  security/ownership policy before any customer approval request.
