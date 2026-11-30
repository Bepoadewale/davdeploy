# test599 — Nova IAM role name repair feedback

Date: 2026-11-30

Execution type: Hosted AWS plan-only generation failed before CodeBuild; local
validation only. No customer workload apply was attempted.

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
- Source commit, protected exact-SHA deployment, and one v57 hosted plan-only
  outcome remain pending. Implementation commit
  `ca48e07e15a4ca251c550f7a256f9d4d5574c17d` passed all seven checks in run
  `46398414117`; automated code review completed with no findings. This
  evidence update will receive its own CI run. Do not claim that any customer
  workload was applied or certified.

## Teardown

No workload resources or plan artifact were created by the v56 run; no
workload teardown was needed. Keep the failed run and submitted review revision
as audit evidence.

## Final boundary

No customer plan was approved or applied. No GPU readiness or lifecycle
certification is established.
