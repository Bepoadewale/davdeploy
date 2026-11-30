# ticket611 — fix Nova Terraform proposal schema and use forced tool output

PR: #611
Branch: `fix/nova-tool-call-611`

## Problem / goal

The v65 hosted plan-only run failed with `too_short` for the top-level
`resources` array after Nova was given selected module contracts and explicit
required capabilities. It stopped before artifact staging, CodeBuild, and
Terraform. Source review found two output-contract defects: Terraform used
ordinary prompt text instead of a forced Bedrock tool call, and the schema
converter overwrote explicit `additionalProperties: true` on
`GeneratedResource.arguments` with `false`. This made the model-facing schema
say the required Terraform arguments map could contain no fields, even though
the typed contract and provider validator require real resource arguments.
The deployed model response is not retained, so the schema contradiction is a
confirmed code defect and a plausible cause of the empty proposal, not proof
of the model's exact reasoning.

This package preserves explicit open or closed object-schema settings and uses
a fixed, forced Nova proposal tool call for Terraform generation. The tool
returns only untrusted proposal data; DavDeploy will not execute it. Existing
Pydantic, trusted-context, account/region, provider, security, ownership,
pricing, approval, and execution checks remain mandatory. Tool use improves
the structure of the response, but does not prove semantic completeness or
guarantee a valid Terraform plan.

## Current evidence

- `origin/main` is `4406fef60606afd7817c9794ee136677e36dddb8` (PR #610).
- Hosted v65 run `4d499fef-d9d3-4c02-bce8-3c502f2380fb` returned
  `NOVA_GENERATION_FAILED`, `proposal_invalid`, with two attempts and one
  semantic repair. Sanitized feedback: `too_short`, `resources`,
  `resource_count`. It produced no artifact, CodeBuild build, or Terraform plan.
- The immutable review `9a1b1c20-d666-4af7-853b-9d3057209162` is submitted,
  undecided, and `UNEXECUTED_APPROVAL_ONLY`. It includes the selected contracts
  and requirements. No customer workload was approved or applied.
- `GeneratedDeploymentProposal.model_json_schema()` marks
  `GeneratedResource.arguments` with `additionalProperties: true`; prior schema
  conversion unconditionally changed it to false. A regression test now proves
  that dynamic Terraform arguments remain open while fixed contract objects
  remain closed.
- AWS Nova 2 documentation recommends schema-backed tool use for complex
  structured output and supports a named tool choice. Nova 2 Lite supports
  client-side tool calling; its Bedrock model card does not list native
  `outputConfig` structured outputs. See
  [Nova tool use](https://docs.aws.amazon.com/nova/latest/nova2-userguide/using-tools.html),
  [Nova prompting guidance](https://docs.aws.amazon.com/nova/latest/nova2-userguide/advanced-prompting-techniques.html),
  and [Nova 2 Lite model card](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-2-lite.html).

## Current repo state

- PR #610 is merged at `4406fef60606afd7817c9794ee136677e36dddb8`; this branch
  starts from that exact main revision.
- Hosted v65 generation failed before artifact staging, CodeBuild, or Terraform.
- The failed model's raw response is unavailable and is not being retrieved.
- No new customer model request or AWS operation has occurred for PR #611.

## Research / references used

- AWS Nova tool use guide and advanced prompting guidance linked above.
- Nova 2 Lite model card linked above.
- Repository contracts in `generated_deployment_contract.py`, adapter in
  `model_gateway.py`, and generation integration in `terraform_generation.py`.

## Scope and boundaries

- Use the named tool only for Terraform proposal generation; leave unrelated
  structured model calls unchanged.
- Preserve explicit `additionalProperties` values during Bedrock schema
  conversion, including the open Terraform arguments map; keep other fixed
  object contracts closed by default.
- Force exactly the proposal tool and pass its input schema through Bedrock
  `toolConfig`; consume only the matching tool-use input as untrusted data.
- Keep the bounded semantic repair and all deterministic validation. Empty or
  malformed proposals must fail before input staging, CodeBuild, or Terraform.
- Do not execute tools, shell, Terraform, AWS, or customer actions from model
  output. Do not add a canned resource graph or silently fill missing resources.
- Do not inspect, log, or persist raw Nova output, customer repository content,
  credentials, plan bytes, or state.
- Do not make another hosted Nova request until this PR is merged and the exact
  control-plane release is verified. After release, make at most one fresh
  unapproved plan-only attempt.

## Work planned for the PR

- Preserve explicit `additionalProperties` during schema normalization.
- Use a single forced proposal tool only for Terraform-generation requests.
- Accept one matching tool-use object and pass it into existing deterministic
  validation; never execute model-supplied actions.
- Add focused adapter and regression tests, then complete repository checks,
  review, protected release, and one unapproved hosted plan-only attempt.

## Acceptance criteria

- [x] Terraform generation sends a forced named tool call with the proposal
      schema; other model purposes retain their existing request path.
- [x] Only one expected tool-use block with object input is accepted. Text-only,
      wrong-tool, malformed, or unexpected provider responses fail safely.
- [x] The extracted object remains untrusted and continues through current strict proposal validation,
      trusted revision and region binding, and plan-level checks.
- [x] The tool call cannot execute anything, and empty proposals still fail
      before staging or any CodeBuild/Terraform work.
- [ ] Focused tests, `make verify`, documentation conventions, and final-head
      CI pass; automated review has no unresolved findings.
- [ ] After protected release, one fresh review-only v66 plan run is inspected
      using safe diagnostics and value-free artifact/pricing evidence. No
      customer-plan approval or apply is included.

## Acceptance status

- [x] Forced proposal tool request and strict expected-tool parsing are
  implemented and locally covered.
- [x] Schema regression coverage and other-purpose compatibility are covered.
- [x] `make verify` passes: 2,224 tests, Ruff, configuration, OpenAPI, and
  Compose syntax. Documentation conventions and diff checks remain.
- [ ] Required CI passes and automated review has no unresolved findings.
- [ ] Protected release succeeds and exact deployed identity is verified.
- [ ] One post-release hosted plan-only run produces a valid saved plan.

## Tests / validation performed

- Focused tests passed: 143 tests in `test_queue_and_model_gateway.py` and
  `test_terraform_generation.py`.
- The initial full run found two stale test fixtures still asserting v65.
  After updating those fixtures, full `make verify` passed: 2,224 tests, Ruff,
  configuration, OpenAPI, and Compose syntax.
- Documentation convention and final diff checks remain.

## Evidence files produced

- `docs/test/test611.md` records offline implementation evidence, the focused
  test result, and the hosted-plan boundary.
- No cloud execution evidence has been produced.

## Boundaries

- No AWS resources were created, modified, or destroyed.
- No customer plan was approved, applied, or destroyed.
- Preserve the failed v65 run and submitted customer review as audit evidence.
- Raw model output, customer repository contents, plan bytes, state, and
  credentials remain uninspected and unlogged.

## Follow-up work

- Finish full verification and documentation convention checks.
- Push the final PR head, review CI and automated findings, merge through PR,
  and deploy only through the protected exact-plan release workflow.
- After deployment, run at most one fresh, unapproved hosted plan-only attempt
  and inspect only safe diagnostics and value-free evidence.
- Stop and request the user's plan decision only if a valid, costed, policy
  checked saved plan is ready.
