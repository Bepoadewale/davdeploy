# test600 — Nova Lambda scope and API deployment references

Date: 2026-11-30

Execution type: Real hosted AWS plan-only generation failures followed by
local validation. No customer workload apply was attempted.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation input; source contents were
not retrieved.

Commit: implementation pending on PR #600.

Deployed baseline: PR #599 merge
`c077efe7c432a364e6bf4d8672b343a290694b84`.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

None by either hosted v57 run. The control-plane package was released through
its protected exact-saved-plan workflow. No customer workload resource or
Terraform plan artifact was created.

## Commands executed

- Protected Terraform plan/apply workflows for PR #599 merge SHA; safe plan
  summary reviewed, exact saved plan applied, and migrations verified.
- AWS read-only identity, health endpoint, and six Lambda package hash checks.
- Authenticated read-only DavDeploy API reads to confirm submitted review
  states and retrieve only allowlisted v57 diagnostics.
- One same-digest revision and one plan-only run were requested; a second
  request was accidentally submitted after the first tool call returned no
  output. Both runs reached terminal `FAILED`; no apply/destroy was possible.

## Observed result

### PR #599 release and v57 baseline

- Protected plan `46400730105` and exact saved-plan apply `46401617736`
  succeeded for PR #599 merge `c077efe7c432a364e6bf4d8672b343a290694b84`.
  The apply workflow verified the saved-plan digest, applied it, and completed
  database migrations. The `terraform-apply` environment review was approved
  after reviewing the value-free plan.
- AWS account `654654474502` returned `/healthz` HTTP 200. All six Lambda
  package hashes matched the exact versioned release ZIP:
  `LM05s2wqQIDRXKh/KkeXfCHIIDK6nxP0pVLK9qjh8X4=`.
- Two fresh revisions remain `SUBMITTED`, `decision=null`,
  `UNEXECUTED_APPROVAL_ONLY`, and have the same source content digest:
  `30fd2d22-285f-48fc-82ba-7026d91a5a02` and
  `3cb3253d-f68f-49bd-be99-4fe95fd73ed4`.
- Run `87f16461-6acf-47a5-82ee-7c0592f4fca6` failed before CodeBuild/Terraform
  with v57 `NOVA_GENERATION_FAILED` / `proposal_invalid`, two attempts/one
  repair, 18,688 input tokens, 3,572 output tokens, 18,353 ms; cost unknown.
  Safe feedback: `unsafe_resource_scope`, `aws_lambda_function.function_name`.
- Run `47a7fada-cc21-4623-8558-2afe55b2f44a` failed before CodeBuild/Terraform
  with v57 `NOVA_GENERATION_FAILED` / `proposal_invalid`, two attempts/one
  repair, 18,684 input tokens, 4,641 output tokens, 23,159 ms; cost unknown.
  Safe feedback: `unknown_reference_output`,
  `aws_apigatewayv2_deployment` -> `aws_apigatewayv2_stage`,
  `resource_name` reference.
- The second run was accidentally requested after the first tool response was
  delayed and returned no visible output. This duplicate is recorded here; no
  raw proposal was retrieved and no artifact, plan, or workload resource
  resulted.

### PR #600 implementation and validation

Focused tests: 265 passed. Full `make verify`: 2,204 passed; Ruff, Actions
configuration, OpenAPI snapshot, and Compose syntax validation passed.
Documentation conventions and diff checks passed. Record final CI/review,
release, deployment identity, and one hosted v58 outcome here. No customer
workload is applied or certified.

Automated review identified a malformed typed reference ID that could raise a
`TypeError` while a valid peer reference was normalized. The normalizer now
checks the ID type before membership testing; a regression test proves the
malformed peer is preserved for strict validation while the valid peer follows
the bounded normalization path. The final implementation head
`f8b86e02af3947a4f7dd49824a5f592b8f5d42ac` passed all seven checks in CI run
`46405674769`, including GitHub-hosted `local-e2e`; automated review of that
head completed without findings. This does not require or start a local
Compose stack.

## Teardown

No customer resources or plan artifacts were created; no workload teardown was
needed. Preserve both failed runs and submitted revisions as audit evidence.

## Final boundary

No customer plan was approved or applied. This evidence does not establish
GPU readiness, customer deployment, or lifecycle certification.
