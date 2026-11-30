# ticket612 — bound the Nova Terraform proposal tool schema

PR: #612
Branch: `fix/nova-shallow-tool-schema-612`

## Problem / goal

The forced tool call deployed in PR #611 improved the v66 response: Nova
returned resource objects instead of an empty graph. Deterministic validation
then rejected the proposal before artifact staging, CodeBuild, or Terraform.
Sanitized errors identified four invalid `resource_type` values, one misplaced
Lambda secret reference, and a missing `requirements` object.

Source inspection found that the tool call is receiving the entire deeply nested
Pydantic schema after a converter strips validation constraints. The schema is
11.5 KB, seven levels deep, contains 16 `$ref` references, and has six
root-level keys (`$defs`, `additionalProperties`, `properties`, `required`,
`title`, `type`). The `resource_type` constraint is only `type: string` because
its pattern is removed. This is a confirmed model-facing schema design defect
that aligns with the sanitized v66 errors; the raw response is unavailable, so
individual errors cannot be attributed to one unsupported keyword with
certainty.

The goal is to give Nova a concise schema compatible with its documented tool
input guidance while keeping the full typed Pydantic contract, trusted context,
provider schema checks, and policy as deterministic authority.

## Current repo state

- PR #611 merged as `459ced8e832941d1652dfc9e5fb2cfb94206664d`; its hosted
  release is verified.
- v66 run `c4185a0a-1609-45a8-83c2-b8c665d0a9d1` is terminal `FAILED`, has no
  artifact, and was not retried.
- Customer revision `10dbb0dd-4c07-4c59-87ac-1b7484af5df8` is submitted,
  undecided, and remains `UNEXECUTED_APPROVAL_ONLY`.
- No customer workload resources were created, changed, or destroyed.

## Research / references used

- [Nova tool use](https://docs.aws.amazon.com/nova/latest/nova2-userguide/using-tools.html): recommends limiting tool schema nesting to two layers, using schema types such as enums, and locally validating JSON schemas and all tool inputs.
- [Nova tool schema definition](https://docs.aws.amazon.com/nova/latest/userguide/tool-use-definition.html): documents supported ToolInputSchema fields and temperature guidance.
- Repository sources: `model_gateway.py`, `terraform_generation.py`, `generated_deployment_contract.py`, `nova_plan_access.py`.

## Work planned for the PR

- Add a compact Nova-specific proposal schema with only documented root fields,
  no `$defs` or `$ref`, and constrained `resource_type` values from the
  existing plan-access allowlist.
- Make proposal-required top-level fields explicit and provide concise field
  descriptions; retain generic dynamic resource arguments for provider-specific
  local validation.
- Preserve strict `GeneratedDeploymentProposal` validation and all existing
  trusted-context, provider-schema, security, ownership, cost, policy, and
  execution checks after tool parsing.
- Add regressions for schema size/shape, required fields, resource-type enum,
  and compatibility with one non-Terraform structured purpose.
- Do not issue another hosted Nova request until the PR is merged and its exact
  control-plane release is verified. Thereafter make at most one fresh
  unapproved v67 plan-only attempt.

## Acceptance criteria

- [x] The Terraform tool schema contains only supported top-level fields and
      no unresolved references or definitions.
- [x] `resource_type` is constrained to the existing plan-access resource
      allowlist; the deterministic validator still rejects all unsupported
      types.
- [x] Required proposal fields, including `requirements`, are explicit.
- [x] Dynamic AWS `arguments` remain model-expressible and are still checked by
      provider-schema and security validators.
- [x] Other model purposes retain their current structured-output behavior.
- [x] Focused tests, `make verify`, and documentation conventions pass.
- [x] Corrected head passes all seven CI checks and automated review has no
      findings. The earlier fixture-ID finding is fixed.
- [ ] After protected deployment, one new unapproved hosted v67 run is
      inspected using safe diagnostics and value-free saved-plan evidence only.
- [ ] No customer approval, apply, or destroy occurs as part of this PR.

## Acceptance status

The compact Nova-specific schema is implemented. Focused tests pass (227
tests), full `make verify` passes (2,224 tests plus lint, configuration,
OpenAPI, and Compose checks), and documentation conventions pass. Corrected
head CI and review pass. Protected deployment and one post-deployment v67
hosted attempt remain. The schema is substantially smaller and avoids
unsupported root keys and
references, while generic resource arguments still permit nested JSON; the
hosted result will determine whether that trade-off is sufficient. The v66 run
remains failed and will not be retried. No valid customer saved plan is
currently verified.

Corrected final-head GitHub Actions run `46537836588` passed all seven checks;
automated review on commit `b0712d56` completed with no findings.

## Tests / validation performed

- Reconciled v66 hosted diagnostics through the authenticated API using only
  fixed validation codes, field paths, and safe static guidance.
- Measured the current tool schema locally: 11,467 JSON bytes, depth 7, 16
  references, six top-level keys; the stripped `resource_type` schema has only
  `type` and `title`.
- The new Terraform tool schema is 3,105 JSON bytes, has only `type`,
  `properties`, and `required` at the root, contains no `$defs` or `$ref`, and
  constrains `resource_type` to all 34 plan-runner-supported AWS types. Trusted
  revision, region, and context digest are fixed by enums derived from the
  current request. Dynamic `arguments` remain open for provider-specific input.
- Focused verification passed: 227 tests across gateway, generator, customer
  review, and plan-run suites.
- Automated review found the compact health assertion schema omitted the two
  required fixture identifiers. The schema now lists the exact RAG and
  inference fixture IDs, the prompt maps each to its assertion kind, and the
  generator regression checks both. Focused tests and full verification pass
  again at this correction.
- No new model request or AWS operation was made for this package.

## Evidence files produced

- `docs/test/test612.md` records the source investigation and implementation
  validation.

## Boundaries

- Keep revision `10dbb0dd-4c07-4c59-87ac-1b7484af5df8` undecided and preserve
  failed runs as audit evidence.
- Do not inspect, log, or persist raw model output, customer repository content,
  credentials, Terraform plan bytes, or state.
- No customer workload approval, apply, or destroy.

## Follow-up work

- Complete the schema change and offline verification, then merge and deploy
  via the protected exact-plan control-plane workflow.
- Queue at most one new v67 hosted plan-only run after deployed identity is
  verified. Stop at the user's decision only if a valid costed,
  policy-checked saved plan exists.
