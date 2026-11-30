# test599 — Nova IAM role name repair feedback

Date: 2026-11-30

Execution type: Hosted AWS plan-only generation failures before CodeBuild;
local validation only. No customer workload apply was attempted.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation input; source contents were
not retrieved.

Commit: pending on PR #599.

Deployed baseline: PR #598 merge
`f856e1f8e7869cd78a968ca7bf410e7f1d9a5251`.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

None by the hosted v56 plan-only run. The control-plane package was deployed
through the protected exact-saved-plan workflow. No customer workload resource
or generated plan artifact was created.

## Commands executed

- Protected Terraform plan/apply workflows for the exact PR #598 merge SHA;
  safe plan summary inspected before applying, then migration verification.
- AWS read-only identity, API health, and Lambda package hash checks.
- Authenticated read-only DavDeploy API calls to verify the unapproved source
  revision and retrieve only the allowlisted v56 generation diagnostics.

## Observed result

### PR #598 release and hosted v56 baseline

- Protected Terraform plan `46391404202` and exact saved-plan apply
  `46392526412` succeeded for the exact PR #598 merge SHA. The GitHub
  `terraform-apply` environment review was approved after inspecting the
  value-free summary. Database migration verification passed.
- `/healthz` returned HTTP 200. All six `davdeploy-*` Lambda package hashes
  matched the exact release ZIP for `f856e1f8`:
  `9490q2fU99072vwM1iy++6iVOE8ywTgGPi9T5kmPo9c=`.
- Same-digest revision `90d1e301-d584-478e-8275-641b19a72d09` remains
  `SUBMITTED`, `decision=null`, `UNEXECUTED_APPROVAL_ONLY`.
- Hosted run `2d5d0e48-8cb7-47ef-9b90-75ee15541cf9` failed before CodeBuild or
  Terraform with `NOVA_GENERATION_FAILED` / `proposal_invalid`, prompt v56,
  two attempts/one semantic repair, 18,673 input tokens, 4,673 output tokens,
  29,344 ms; estimated cost unavailable. Sanitized feedback is
  `plan_access_profile_mismatch`, category `unsafe_resource_scope`, resource
  `aws_iam_role`, field `name`. No raw proposal was retrieved and no artifact,
  plan, or customer resources resulted.

## PR #599 implementation and validation

- Focused generation/access-feedback/run suites: 192 passed. Full
  `make verify`: 2,192 passed; Ruff, Actions configuration, OpenAPI snapshot,
  and Compose syntax checks passed. Docs conventions and `git diff --check`
  passed.
- Implementation commit `ca48e07e15a4ca251c550f7a256f9d4d5574c17d` passed all
  seven checks in run `46398414117`; automated review found no issues. Evidence
  commit `78d6ab0155ee08104f9fabc2d7886be248ecb9c0` passed all seven checks in
  `46399296802`. PR #599 merged as `c077efe7c432a364e6bf4d8672b343a290694b84`;
  merged-main CI `46399986615` passed. Protected plan `46400730105` and apply
  `46401617736` succeeded; migrations passed. `/healthz` returned HTTP 200,
  and six Lambda hashes matched the exact release ZIP
  (`LM05s2wqQIDRXKh/KkeXfCHIIDK6nxP0pVLK9qjh8X4=`).
- Same-digest revisions `30fd2d22-285f-48fc-82ba-7026d91a5a02` and
  `3cb3253d-f68f-49bd-be99-4fe95fd73ed4` remain submitted and unapproved.
- v57 run `87f16461-6acf-47a5-82ee-7c0592f4fca6` failed before CodeBuild or
  Terraform with `NOVA_GENERATION_FAILED` / `proposal_invalid`, two attempts/
  one repair, 18,688 input tokens, 3,572 output tokens, 18,353 ms; cost
  unavailable. Safe issue: `unsafe_resource_scope`,
  `aws_lambda_function.function_name`.
- v57 run `47a7fada-cc21-4623-8558-2afe55b2f44a` failed before CodeBuild or
  Terraform with `NOVA_GENERATION_FAILED` / `proposal_invalid`, two attempts/
  one repair, 18,684 input tokens, 4,641 output tokens, 23,159 ms; cost
  unavailable. Safe issue: `unknown_reference_output`,
  `aws_apigatewayv2_deployment` -> `aws_apigatewayv2_stage`,
  `resource_name` reference.
- The second run was an accidental duplicate after the first tool response
  returned no visible output. Both reviews remain `decision=null` and
  `UNEXECUTED_APPROVAL_ONLY`. No raw proposal, artifact, plan, or workload
  resource was retrieved or created. PR #600 addresses both shapes; see
  `test600.md`.

## Teardown

No workload resources or plan artifact were created by the v56 or either v57
run; no workload teardown was needed. Keep all failed runs and submitted
review revisions as audit evidence.

## Final boundary

No customer plan was approved or applied. No GPU readiness or lifecycle
certification is established.
