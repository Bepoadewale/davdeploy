# test602 — PR #601 protected release evidence

Date: 2026-11-30

Execution type: Protected control-plane Terraform plan/apply, release identity
checks, and hosted Nova v58 plan-only failure.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation input; source contents were
not retrieved.

Commit: documentation pending on PR #602.

Deployed baseline: PR #601 merge
`474a66d736d796c3101a50e45bfe0271e6d72815`.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

Only the protected control-plane saved plan was applied. The hosted v58 Nova
run failed before CodeBuild/Terraform and created no customer resources or plan
artifact.

## Commands executed

- Protected plan `46415856312` and exact-saved-plan apply `46416835445`.
- Read-only AWS account, Lambda package-hash, exact versioned release-object,
  and API `/healthz` checks.
- Authenticated API reads for the submitted review state and allowlisted v58
  generation diagnostics.

## Observed result

- Merged-main CI `46415082057` passed all seven checks for PR #601 merge SHA.
- Plan `46415856312`: applyable/complete/no errors; 0 adds, 8 updates,
  0 destroys/replacements; one existing drift update; eight unchanged public
  outputs. Six Lambda packages and the plan-only CodeBuild package reference
  updated. IAM action/resource/condition scope was unchanged. Hosted
  certification remained disabled.
- Apply `46416835445` succeeded for the exact saved plan and completed database
  migrations. AWS account `654654474502` was verified and `/healthz` returned
  HTTP 200.
- All six Lambda package hashes were
  `pnN6Mgk8/iGUUUWwhRwOVpoDE4PpCQLM+H5AjzFrmR8=`. The exact versioned release
  ZIP for the merged SHA matched the deployed `davdeploy-api` `CodeSha256`.
- Submitted review revision
  `f5991b07-ffb4-4646-bdd8-c68cf25cd660` remains `SUBMITTED`,
  `decision=null`, with the same source digest as prior revisions.
- Hosted v58 run `b35abd43-0302-40f3-ac0a-7c50d837dd9b` failed terminally
  before CodeBuild/Terraform with two attempts/one repair, 19,048 input
  tokens, 4,115 output tokens, 18,484 ms, and unknown estimated cost. Safe
  feedback: `plan_access_profile_mismatch`, category
  `unsafe_resource_scope`, `aws_iam_role.name`. No raw model output was
  retrieved. No artifact, plan, or workload resulted. Preserve this run and
  do not retry it.

## PR #602 continuation

Record one fresh submitted, unapproved same-digest revision and one hosted v59
plan-only run here. Do not claim customer apply, GPU readiness, or lifecycle
certification.

## Teardown

No customer workload resources or plan artifacts were created, so no workload
teardown was needed.

## Final boundary

The control-plane release and v58 failure do not establish a valid Nova plan,
customer deployment, GPU readiness, or lifecycle certification.
